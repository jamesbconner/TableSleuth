"""Reads what an Iceberg manifest says about the columns of each data file."""

import struct
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final

import pyarrow as pa
import pyarrow.compute as pc
from pyiceberg.conversions import from_bytes
from pyiceberg.manifest import DataFile, DataFileContent, ManifestFile
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.transforms import VoidTransform
from pyiceberg.types import (
    DateType,
    DecimalType,
    DoubleType,
    FloatType,
    GeographyType,
    GeometryType,
    IcebergType,
    IntegerType,
    ListType,
    LongType,
    MapType,
    NestedField,
    PrimitiveType,
    StructType,
    TimestampNanoType,
    TimestampType,
    TimestamptzNanoType,
    TimestamptzType,
    TimeType,
    UnknownType,
)

from tablesleuth.services.inspection.column_searches import MOST_VALUES, ColumnFiles

_WHOLE: Final = (
    DateType,
    IntegerType,
    LongType,
    TimeType,
    TimestampNanoType,
    TimestampType,
    TimestamptzNanoType,
    TimestamptzType,
)
_NOT_SEARCHED: Final = (GeographyType, GeometryType, UnknownType)


@dataclass(frozen=True)
class _Leaf:
    """A column that has values of its own."""

    id: int
    path: str
    # None when its values can't be searched for.
    type: PrimitiveType | None


@dataclass(frozen=True)
class Columns:
    """Which columns to read from manifests."""

    leaves: list[_Leaf]
    searched: list[_Leaf]
    left_out: int


def _leaves(fields: Iterable[NestedField], prefix: str, *, in_list: bool) -> Iterator[_Leaf]:
    for field in fields:
        name = f"{prefix}{field.name}"
        yield from _inside(field.field_id, field.field_type, name, in_list=in_list)


def _inside(number: int, kind: IcebergType, path: str, *, in_list: bool) -> Iterator[_Leaf]:
    if isinstance(kind, StructType):
        yield from _leaves(kind.fields, f"{path}.", in_list=in_list)
    elif isinstance(kind, ListType):
        yield from _inside(kind.element_id, kind.element_type, f"{path}.element", in_list=True)
    elif isinstance(kind, MapType):
        yield from _inside(kind.key_id, kind.key_type, f"{path}.key", in_list=True)
        yield from _inside(kind.value_id, kind.value_type, f"{path}.value", in_list=True)
    elif isinstance(kind, PrimitiveType) and not in_list and not isinstance(kind, _NOT_SEARCHED):
        yield _Leaf(number, path, kind)
    else:
        yield _Leaf(number, path, None)


def choose_columns(schema: Schema, manifests: Sequence[ManifestFile]) -> Columns:
    """Return the columns to read, as many as the number of files allows."""
    leaves = list(_leaves(schema.fields, "", in_list=False))
    can = [leaf for leaf in leaves if leaf.type]
    files = sum(
        (each.added_files_count or 0) + (each.existing_files_count or 0) for each in manifests
    )
    searched = can[: MOST_VALUES // max(files, 1)]
    return Columns(leaves, searched, len(can) - len(searched))


def _number(code: str) -> Callable[[bytes], Any]:
    read = struct.Struct(code).unpack
    return lambda value: read(value)[0]


_READ: Final = {"q": _number("<q"), "i": _number("<i"), "d": _number("<d"), "f": _number("<f")}


def _reader(kind: PrimitiveType) -> tuple[pa.DataType, Callable[[bytes], Any]]:
    """Return how to keep the limits of a type so that Arrow puts them in the right order.

    A limit that was written before the type was widened is shorter.
    """
    if isinstance(kind, _WHOLE):
        return pa.int64(), lambda value: _READ["q" if len(value) == 8 else "i"](value)
    if isinstance(kind, (DoubleType, FloatType)):
        return pa.float64(), lambda value: _READ["d" if len(value) == 8 else "f"](value)
    if isinstance(kind, DecimalType):
        return pa.decimal128(38, kind.scale), lambda value: from_bytes(kind, value)
    # Text in UTF-8 has the same order as its characters. So do the others, as Iceberg writes them.
    return pa.binary(), lambda value: value


def _limits(leaf: _Leaf, found: list[dict[int, bytes]]) -> pa.Array:
    if leaf.type is None:
        raise TypeError("Values of this column can't be searched for")
    kind, read = _reader(leaf.type)
    values = []
    for each in found:
        limit = each.get(leaf.id)
        try:
            values.append(None if limit is None else read(limit))
        except ArithmeticError, struct.error, ValueError:
            # Damaged, or written by something that doesn't keep to the format.
            values.append(None)
    limits = pa.array(values, kind)
    return pc.if_else(pc.is_nan(limits), None, limits) if pa.types.is_floating(kind) else limits


def _is_empty(file: DataFile, number: int) -> bool:
    """Return whether no value of a column in this file can be searched for."""
    values = (file.value_counts or {}).get(number)
    if values is None:
        return file.record_count == 0
    nulls = (file.null_value_counts or {}).get(number)
    return values in (nulls, (file.nan_value_counts or {}).get(number))


def _partition_places(table: Table, spec_id: int, number: int) -> list[int]:
    """Return which partition fields are made from a column."""
    # Format v1 keeps a dropped partition field as void.
    return [
        place
        for place, field in enumerate(table.specs()[spec_id].fields)
        if field.source_id == number and not isinstance(field.transform, VoidTransform)
    ]


def read_columns(
    table: Table, manifest: ManifestFile, files: Sequence[DataFile], columns: Columns
) -> pa.Table:
    """Return what a manifest says about some columns, with one row for each data file."""
    data = [file for file in files if file.content == DataFileContent.DATA]
    sizes = [file.column_sizes or {} for file in data]
    found: dict[str, pa.Array] = {
        "size": pa.array([file.file_size_in_bytes for file in data], pa.int64()),
        "spec": pa.array([manifest.partition_spec_id] * len(data), pa.int32()),
    }
    for leaf in columns.leaves:
        found[f"{leaf.id} bytes"] = pa.array([each.get(leaf.id) for each in sizes], pa.int64())
    lows = [file.lower_bounds or {} for file in data]
    highs = [file.upper_bounds or {} for file in data]
    for leaf in columns.searched:
        found[f"{leaf.id} low"] = _limits(leaf, lows)
        found[f"{leaf.id} high"] = _limits(leaf, highs)
        empty = [_is_empty(file, leaf.id) for file in data]
        found[f"{leaf.id} empty"] = pa.array(empty, pa.bool_())
        places = _partition_places(table, manifest.partition_spec_id, leaf.id)
        parts = [repr([file.partition[place] for place in places]) for file in data]
        found[f"{leaf.id} part"] = pa.array(parts if places else [None] * len(data), pa.string())
    return pa.table(found)


def join_columns(
    found: Sequence[pa.Table], columns: Columns
) -> tuple[list[ColumnFiles], list[int], list[int]]:
    """Put together what every manifest says.

    Returns:
        The columns, the size of each file, and the way of partitioning that it was written with.
    """
    files = pa.concat_tables(found)
    searched = {leaf.id for leaf in columns.searched}

    def describe(leaf: _Leaf) -> ColumnFiles:
        size = files[f"{leaf.id} bytes"]
        # A sum without some files would be too small.
        total = pc.sum(size).as_py() if size.null_count == 0 else None
        if leaf.id not in searched:
            return ColumnFiles(leaf.id, leaf.path, total)
        return ColumnFiles(
            id=leaf.id,
            path=leaf.path,
            bytes=total,
            low=files[f"{leaf.id} low"],
            high=files[f"{leaf.id} high"],
            empty=files[f"{leaf.id} empty"].to_pylist(),
            parts=files[f"{leaf.id} part"].to_pylist(),
        )

    described = [describe(leaf) for leaf in columns.leaves]
    return described, files["size"].to_pylist(), files["spec"].to_pylist()
