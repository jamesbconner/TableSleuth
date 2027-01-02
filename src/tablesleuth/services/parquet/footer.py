"""Describes a Parquet file from its footer, without reading any rows."""

import json
import math
import struct
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final

import pyarrow as pa
import pyarrow.parquet as pq

from tablesleuth.schemas.parquet import FilePart, ParquetColumn, ParquetVariant, RowGroup
from tablesleuth.services.parquet.newer import (
    describe_shapes,
    describe_variants,
    reference_system,
)

TEXT_LENGTH: Final = 200

_MAGIC: Final = b"PAR1"
_ENCRYPTED_MAGIC: Final = b"PARE"
# The length of the footer, and the magic bytes.
_END: Final = 8
# Most footers are smaller, and then one request to S3 is enough.
_FIRST_READ: Final = 64 * 1024

_LARGEST: Final = 100_000_000

_ENCRYPTED: Final = "This Parquet file is encrypted, which TableSleuth can't read"


class UnreadableError(Exception):
    """This is not a Parquet file that can be read. The message is safe to show."""


@dataclass(frozen=True)
class Description:
    """What a footer says."""

    rows: int
    written_by: str | None
    format_version: str
    # Of the columns, without the fields inside them.
    names: list[str]
    row_groups: list[RowGroup]
    # None when it can't be told where they are.
    parts: list[FilePart] | None
    columns: list[ParquetColumn]
    variants: list[ParquetVariant]


def read_footer(file: pa.NativeFile, size: int) -> bytes:
    """Return the bytes with which a Parquet file describes itself, without looking into them.

    Raises:
        UnreadableError: It is not a Parquet file, or it is encrypted.
    """
    end = _read_end(file, size, _FIRST_READ)
    magic = end[-4:]
    if magic == _ENCRYPTED_MAGIC:
        raise UnreadableError(_ENCRYPTED)
    length = int.from_bytes(end[-_END:-4], "little")
    if magic != _MAGIC or length + _END > size:
        raise UnreadableError("This is not a whole Parquet file")
    if length > _LARGEST:
        raise UnreadableError("The footer of this Parquet file is larger than 100 MB")
    if length + _END > len(end):
        end = _read_end(file, size, length + _END)
    return end[-length - _END : -_END]


def _parse(footer: bytes) -> pq.FileMetaData:
    length = len(footer).to_bytes(4, "little")
    try:
        metadata = pq.read_metadata(pa.BufferReader(_MAGIC + footer + length + _MAGIC))
    except pa.ArrowException, OSError:
        raise UnreadableError("The footer of this Parquet file can't be read") from None
    # A signature follows when only some columns are encrypted. PyArrow would end the process when
    # asked about one of them.
    if metadata.serialized_size != len(footer):
        raise UnreadableError(_ENCRYPTED)
    return metadata


def _read_end(file: pa.NativeFile, size: int, length: int) -> bytes:
    file.seek(max(0, size - length))
    return bytes(file.read())


def _shorten(text: str) -> str:
    return f"{text[:TEXT_LENGTH]}…" if len(text) > TEXT_LENGTH else text


def _show_binary(value: bytes) -> str:
    text = f"0x{value[: TEXT_LENGTH // 2].hex()}"
    return f"{text}…" if len(value) > TEXT_LENGTH // 2 else text


def _show_as(kind: pa.DataType) -> Callable[[int], str]:
    """Write dates and times. Python has none before the year 1, after 9999, or in nanoseconds."""
    stored = pa.int32() if kind.bit_width == 32 else pa.int64()
    return lambda value: str(pa.scalar(value, stored).cast(kind).cast(pa.string()).as_py())


_UNITS: Final = {"milliseconds": "ms", "microseconds": "us", "nanoseconds": "ns"}


def _raw_reader(logical: dict[str, Any]) -> Callable[[Any], str] | None:
    """Return what writes the stored form of a value, for types that need that."""
    match logical["Type"]:
        case "String" | "Enum" | "JSON":
            # A writer may have cut the text in the middle of a character.
            return lambda value: _shorten(value.decode(errors="replace"))
        case "Date":
            return _show_as(pa.date32())
        case "Time":
            unit = _UNITS[logical["timeUnit"]]
            return _show_as(pa.time32(unit) if unit == "ms" else pa.time64(unit))
        case "Timestamp":
            show = _show_as(pa.timestamp(_UNITS[logical["timeUnit"]]))
            return (lambda value: f"{show(value)} UTC") if logical["isAdjustedToUTC"] else show
        case "UUID":
            return lambda value: str(uuid.UUID(bytes=value))
    return None


def _show(value: Any) -> str:
    return _show_binary(value) if isinstance(value, bytes) else _shorten(str(value))


def _logical(column: pq.ColumnSchema) -> dict[str, Any]:
    return dict(json.loads(column.logical_type.to_json()))


def _limits(
    column: pq.ColumnSchema, statistics: Sequence[pq.Statistics]
) -> tuple[str | None, str | None]:
    """Return the smallest and the largest value that some statistics have."""
    logical = _logical(column)
    raw = _raw_reader(logical)
    if raw is not None:
        pairs = [(each.min_raw, each.max_raw) for each in statistics]
    else:
        pairs = [(each.min, each.max) for each in statistics]
    if logical["Type"] == "Float16":
        pairs = [(struct.unpack("<e", low)[0], struct.unpack("<e", high)[0]) for low, high in pairs]
    # "Not a number" has no order, so nothing follows from it.
    if not pairs or any(isinstance(each, float) and math.isnan(each) for p in pairs for each in p):
        return None, None
    show = raw or _show
    return show(min(low for low, _ in pairs)), show(max(high for _, high in pairs))


def _known_limits(
    column: pq.ColumnSchema, chunks: Sequence[pq.ColumnChunkMetaData]
) -> tuple[str | None, str | None]:
    """Return the limits of a column, or nothing when a part of it doesn't say."""
    found = []
    for chunk in chunks:
        statistics = chunk.statistics
        if statistics is not None and statistics.has_min_max:
            found.append(statistics)
        elif _nulls(chunk) != chunk.num_values:
            return None, None
    return _limits(column, found)


def _nulls(chunk: pq.ColumnChunkMetaData) -> int | None:
    statistics = chunk.statistics
    if statistics is None or not statistics.has_null_count:
        return None
    return int(statistics.null_count)


def _type(column: pq.ColumnSchema) -> str:
    """Return what a column holds, in the words of the Parquet format."""
    logical = _logical(column)
    match logical["Type"]:
        case "None":
            return str(column.physical_type)
        case "Decimal":
            return f"Decimal({logical['precision']}, {logical['scale']})"
        case "Timestamp" | "Time":
            zone = "UTC" if logical["isAdjustedToUTC"] else "no time zone"
            return f"{logical['Type']} ({logical['timeUnit']}, {zone})"
        case "Int":
            return f"{'Int' if logical['isSigned'] else 'UInt'}{logical['bitWidth']}"
        case "Geometry" | "Geography":
            return f"{logical['Type']} ({reference_system(logical)})"
    return str(logical["Type"])


def _column(metadata: pq.FileMetaData, index: int, groups: Sequence[int]) -> ParquetColumn:
    column = metadata.schema.column(index)
    chunks = [metadata.row_group(group).column(index) for group in groups]
    nulls = [_nulls(chunk) for chunk in chunks]
    smallest, largest = _known_limits(column, chunks)
    return ParquetColumn(
        path=column.path,
        type=_type(column),
        physical_type=column.physical_type,
        definition_level=column.max_definition_level,
        repetition_level=column.max_repetition_level,
        values=sum(chunk.num_values for chunk in chunks),
        nulls=None if None in nulls else sum(each for each in nulls if each is not None),
        smallest=smallest,
        largest=largest,
        bytes=sum(chunk.total_compressed_size for chunk in chunks),
        unpacked_bytes=sum(chunk.total_uncompressed_size for chunk in chunks),
        compression=sorted({chunk.compression for chunk in chunks}),
        encodings=sorted({name for chunk in chunks for name in chunk.encodings}),
        # Both parts are needed: the values of each page, and where it is.
        page_index=sum(chunk.has_column_index and chunk.has_offset_index for chunk in chunks),
        bloom_filter=sum(chunk.bloom_filter_offset is not None for chunk in chunks),
        shapes=describe_shapes(chunks)
        if _logical(column)["Type"] in ("Geometry", "Geography")
        else None,
        places=None,
    )


def _describe_columns(metadata: pq.FileMetaData, group: int | None) -> list[ParquetColumn]:
    """Describe every column, in one row group or in the whole file."""
    groups = range(metadata.num_row_groups) if group is None else [group]
    return [_column(metadata, index, groups) for index in range(metadata.num_columns)]


def _describe_groups(metadata: pq.FileMetaData) -> list[RowGroup]:
    """Describe every row group."""
    found = []
    for index in range(metadata.num_row_groups):
        group = metadata.row_group(index)
        chunks = [group.column(each) for each in range(group.num_columns)]
        order = [
            f"{metadata.schema.column(each.column_index).path}"
            f" {'descending' if each.descending else 'ascending'}"
            for each in group.sorting_columns
        ]
        found.append(
            RowGroup(
                rows=group.num_rows,
                bytes=sum(chunk.total_compressed_size for chunk in chunks),
                unpacked_bytes=group.total_byte_size,
                sorted_by=order,
            )
        )
    return found


def _names(metadata: pq.FileMetaData) -> list[str]:
    try:
        return list(metadata.schema.to_arrow_schema().names)
    except pa.ArrowException:
        # It has a type that Arrow doesn't know. A name with a dot is cut off here.
        paths = [metadata.schema.column(each).path for each in range(metadata.num_columns)]
        return list(dict.fromkeys(path.split(".")[0] for path in paths))


def _locate(
    footer: bytes,
    size: int,
    columns: list[ParquetColumn],
    group: int | None,
    groups: int,
    folder: str,
) -> list[FilePart] | None:
    """Return the parts of the file, and add their places to the columns of a single row group."""
    # DuckDB takes a while to load, which the helper process shouldn't do before it is needed.
    from tablesleuth.services.parquet.layout import find_parts, places_of, read_chunks

    chunks = read_chunks(footer, groups * len(columns), folder)
    parts = None if chunks is None else find_parts(chunks, size, len(footer))
    if chunks is None or parts is None:
        return None
    only = 0 if groups == 1 else group
    for chunk in chunks:
        if chunk.group == only:
            columns[chunk.column].places = places_of(chunk)
    return parts


def describe(footer: bytes, size: int, group: int | None, folder: str) -> Description:
    """Describe a file from its footer. PyArrow can end the process here, so use another one.

    Args:
        footer: As ``read_footer`` returned it.
        size: Of the whole file.
        group: Describe the columns of only this row group, or none if there is no such group.
        folder: An empty one, for a temporary file.

    Raises:
        UnreadableError: It is damaged or encrypted.
    """
    metadata = _parse(footer)
    groups = metadata.num_row_groups
    known = group is None or group < groups
    columns = _describe_columns(metadata, group) if known else []
    return Description(
        rows=metadata.num_rows,
        written_by=metadata.created_by or None,
        format_version=str(metadata.format_version),
        names=_names(metadata),
        row_groups=_describe_groups(metadata),
        parts=_locate(footer, size, columns, group, groups, folder) if known else None,
        columns=columns,
        variants=describe_variants(metadata.schema, columns),
    )
