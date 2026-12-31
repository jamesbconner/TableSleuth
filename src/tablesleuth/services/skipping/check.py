"""Finds out which parts of a Parquet file can't have a value, without reading its rows."""

from dataclasses import dataclass
from typing import Any, Final

import duckdb

from tablesleuth.schemas.skipping import SkipCheck
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import Scan, check_value, is_simple

# True only when both limits are known and one of them rules the value out. A writer can shorten
# them, but only to something smaller or larger.
_RULED_OUT: Final = (
    "coalesce(TRY_CAST({low} AS {kind}) > CAST(? AS {kind}), false) "
    "OR coalesce(TRY_CAST({high} AS {kind}) < CAST(? AS {kind}), false)"
)


@dataclass(frozen=True)
class _Group:
    rows: int
    ruled_out: bool
    has_bloom_filter: bool
    has_page_index: bool


def _type_of(connection: duckdb.DuckDBPyConnection, scan: Scan, column: str) -> str:
    described = connection.execute(
        f"DESCRIBE SELECT * FROM {scan.function}",  # nosec B608
        scan.arguments,
    ).fetchall()
    kind = next((str(kind) for name, kind, *_ in described if name == column), None)
    if kind is None:
        raise ConnectionFailedError(f"There is no column {column} here")
    if not is_simple(kind):
        raise ConnectionFailedError("Values of this type can't be looked for")
    return kind


def _ruled_out(kind: str, low: str, high: str) -> str:
    return _RULED_OUT.format(kind=kind, low=low, high=high)


def _groups(
    connection: duckdb.DuckDBPyConnection, path: Any, column: str, kind: str, value: str
) -> dict[int, _Group]:
    ruled_out = _ruled_out(kind, "stats_min_value", "stats_max_value")
    found = connection.execute(
        # The type is DuckDB's own word for it.
        f"SELECT row_group_id, row_group_num_rows, {ruled_out}, "  # nosec B608
        "bloom_filter_offset IS NOT NULL, "
        "column_index_offset IS NOT NULL AND offset_index_offset IS NOT NULL "
        "FROM parquet_metadata(?) WHERE path_in_schema = ?",
        [value, value, path, column],
    ).fetchall()
    groups = {number: _Group(*facts) for number, *facts in found}
    if len(groups) != len(found):
        raise ConnectionFailedError("The file has several columns with this name")
    return groups


def _by_bloom_filter(
    connection: duckdb.DuckDBPyConnection, path: Any, column: str, kind: str, value: str
) -> set[int]:
    found = connection.execute(
        "SELECT row_group_id FROM "  # nosec B608
        f"parquet_bloom_probe(?, ?, CAST(? AS {kind})) WHERE bloom_filter_excludes",
        [path, column, value],
    ).fetchall()
    return {number for (number,) in found}


def _pages(
    connection: duckdb.DuckDBPyConnection, path: Any, column: str, kind: str, value: str
) -> list[tuple[int, int, bool]]:
    """Return each page's row group and rows, and whether it is ruled out."""
    ruled_out = _ruled_out(kind, "min_value", "max_value")
    return connection.execute(
        f"SELECT row_group_id, num_rows, null_page OR {ruled_out} "  # nosec B608
        "FROM parquet_page_index(?) WHERE path_in_schema = ?",
        [value, value, path, column],
    ).fetchall()


def check(connection: duckdb.DuckDBPyConnection, scan: Scan, column: str, value: str) -> SkipCheck:
    """Say how much of a file has to be read to find the rows with a value.

    Args:
        connection: Can read the file.
        scan: The file.
        column: Its name. A field inside a column has none of its own.
        value: As text.

    Raises:
        ConnectionFailedError: There is no such column, or it can't have such a value.
    """
    kind = _type_of(connection, scan, column)
    check_value(connection, kind, value)
    asked = (connection, scan.arguments[0], column, kind, value)
    groups = _groups(*asked)
    left = {number for number, group in groups.items() if not group.ruled_out}
    # DuckDB gives the same answer for "may be in there" and "has no filter".
    with_filter = {number for number in left if groups[number].has_bloom_filter}
    by_filter = with_filter & _by_bloom_filter(*asked) if with_filter else set()
    left -= by_filter
    with_index = {number for number in left if groups[number].has_page_index}
    pages = [page for page in _pages(*asked) if page[0] in with_index] if with_index else []
    skipped = [rows for _, rows, ruled_out in pages if ruled_out]
    return SkipCheck(
        row_groups=len(groups),
        rows=sum(group.rows for group in groups.values()),
        by_limits=sum(group.ruled_out for group in groups.values()),
        with_bloom_filter=len(with_filter),
        by_bloom_filter=len(by_filter),
        with_page_index=len(with_index),
        pages=len(pages),
        by_page_index=len(skipped),
        rows_left=sum(groups[number].rows for number in left) - sum(skipped),
    )
