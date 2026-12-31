"""Reads the first rows of a table or file, as text."""

from datetime import UTC, datetime
from typing import Final

import duckdb

from tablesleuth.schemas.samples import Sample, SampleColumn
from tablesleuth.services.queries import Scan, quote_name, shorten

ROWS: Final = 100
COLUMNS: Final = 500


def _can_show(kind: str) -> bool:
    # No test table has geometry, because PyIceberg can't open the ones that Spark writes. The
    # type can also be inside another one.
    return "GEOMETRY" not in kind and "GEOGRAPHY" not in kind


def _as_text(name: str, kind: str) -> str:
    return shorten(quote_name(name)) if _can_show(kind) else "NULL"


def texts_of(
    connection: duckdb.DuckDBPyConnection, table: str, most: int
) -> tuple[list[SampleColumn], int, str]:
    """Return a table's first columns, how many it has, and the SQL that gives them as text.

    Args:
        connection: Has the table.
        table: One that this program made, so its name is safe.
        most: How many columns to return.
    """
    described = connection.execute(f"DESCRIBE {table}").fetchall()
    columns = [
        SampleColumn(name=str(name), type=str(kind), can_show=_can_show(str(kind)))
        for name, kind, *_ in described
    ]
    shown = columns[:most]
    return shown, len(columns), ", ".join(_as_text(each.name, each.type) for each in shown)


def read_rows(connection: duckdb.DuckDBPyConnection, scan: Scan) -> Sample:
    """Read the first rows that DuckDB finds."""
    # Kept in memory, because asking for the columns first would open the table twice. The
    # function is one of the texts above.
    connection.execute(
        f"CREATE TEMP TABLE found AS SELECT * FROM {scan.function} LIMIT {ROWS}",  # nosec B608
        scan.arguments,
    )
    columns, total, texts = texts_of(connection, "found", COLUMNS)
    rows = connection.execute(f"SELECT {texts} FROM found").fetchall()  # nosec B608
    return Sample(
        columns=columns,
        more_columns=total - len(columns),
        rows=[list(row) for row in rows],
        read_at=datetime.now(UTC),
    )
