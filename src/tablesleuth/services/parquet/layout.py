"""Finds where each part of a Parquet file is.

DuckDB tells it, because PyArrow doesn't say where the indexes are.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final, NamedTuple

import duckdb

from tablesleuth.schemas.parquet import ColumnPlaces, FilePart, PartKind

# Finding more parts than this takes seconds, and nobody could see them in a drawing.
_MOST_CHUNKS: Final = 100_000

_MAGIC: Final = b"PAR1"
# After the footer: its length, and the magic bytes again.
_END: Final = 8

_QUERY: Final = """
    SELECT row_group_id, column_id, total_compressed_size, dictionary_page_offset,
        data_page_offset, bloom_filter_offset, bloom_filter_length, column_index_offset,
        column_index_length, offset_index_offset, offset_index_length
    FROM parquet_metadata(?) ORDER BY row_group_id, column_id
"""


class Chunk(NamedTuple):
    """The values of one column in one row group, and what belongs to them."""

    group: int
    column: int
    bytes: int
    # All of these are counted from the start of the file. Some writers put 0 for "none".
    dictionary: int | None
    data: int | None
    bloom_filter: int | None
    bloom_filter_bytes: int | None
    column_index: int | None
    column_index_bytes: int | None
    offset_index: int | None
    offset_index_bytes: int | None

    @property
    def start(self) -> int:
        """Where the first of its pages is."""
        return min((each for each in (self.dictionary, self.data) if each), default=0)


class _Piece(NamedTuple):
    start: int
    end: int
    kind: PartKind
    group: int | None = None


def read_chunks(footer: bytes, number: int, folder: str) -> list[Chunk] | None:
    """Return where the parts of every column are, or nothing if that can't be told.

    Args:
        footer: Of a file that PyArrow could read.
        number: How many there are, which is the columns times the row groups.
        folder: For a file without the rows, as DuckDB only reads files. Empty, and only for this.
    """
    if number > _MOST_CHUNKS:
        return None
    path = Path(folder) / "footer.parquet"
    path.write_bytes(_MAGIC + footer + len(footer).to_bytes(4, "little") + _MAGIC)
    config: dict[str, Any] = {
        "autoinstall_known_extensions": False,
        "autoload_known_extensions": False,
    }
    try:
        with duckdb.connect(config=config) as connection:
            rows = connection.execute(_QUERY, [str(path)]).fetchall()
    except duckdb.Error:
        return None
    return [Chunk(*row) for row in rows] if len(rows) == number else None


def _pieces(chunk: Chunk) -> Iterable[_Piece]:
    yield _Piece(chunk.start, chunk.start + chunk.bytes, "row group", chunk.group)
    others: list[tuple[PartKind, int | None, int | None]] = [
        ("bloom filters", chunk.bloom_filter, chunk.bloom_filter_bytes),
        ("page indexes", chunk.column_index, chunk.column_index_bytes),
        ("page indexes", chunk.offset_index, chunk.offset_index_bytes),
    ]
    for kind, start, length in others:
        # Older files don't say how long a bloom filter is.
        if start and length:
            yield _Piece(start, start + length, kind)


def find_parts(chunks: Iterable[Chunk], size: int, footer_bytes: int) -> list[FilePart] | None:
    """Return the parts that a file consists of, in order and without gaps.

    Args:
        chunks: Every column of every row group.
        size: Of the file.
        footer_bytes: Of its footer, without what follows.

    Returns:
        Nothing when the places can't all be right, because two parts would overlap.
    """
    pieces = [
        _Piece(0, len(_MAGIC), "header"),
        *(piece for chunk in chunks for piece in _pieces(chunk) if piece.end > piece.start),
        _Piece(size - footer_bytes - _END, size, "footer"),
    ]
    found: list[_Piece] = []
    for piece in sorted(pieces):
        end = found[-1].end if found else 0
        if piece.start < end:
            return None
        if piece.start > end:
            found.append(_Piece(end, piece.start, "other"))
        last = found[-1] if found else None
        if last and (last.kind, last.group) == (piece.kind, piece.group):
            found[-1] = last._replace(end=piece.end)
        else:
            found.append(piece)
    return [
        FilePart(kind=kind, start=start, bytes=end - start, row_group=group)
        for start, end, kind, group in found
    ]


def places_of(chunk: Chunk) -> ColumnPlaces:
    """Return where the parts of one column start."""
    return ColumnPlaces(
        start=chunk.start,
        dictionary=chunk.dictionary or None,
        data=chunk.data or None,
        bloom_filter=chunk.bloom_filter or None,
        column_index=chunk.column_index or None,
        offset_index=chunk.offset_index or None,
    )
