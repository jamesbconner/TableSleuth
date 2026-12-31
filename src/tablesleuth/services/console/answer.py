"""Runs a checked query, and returns its rows as text."""

import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final

import duckdb

from tablesleuth.schemas.console import ConsoleResult
from tablesleuth.services.queries import Scan, quote_name, written_out
from tablesleuth.services.samples import texts_of

ROWS: Final = 1000
COLUMNS: Final = 200
# Of all values together. More would be slow to send and to show.
CHARACTERS: Final = 5_000_000
_AT_ONCE: Final = 100

# About the query itself. Others are about files, and can name them in odd ways.
_ABOUT_THE_QUERY: Final = (
    duckdb.BinderException,
    duckdb.CatalogException,
    duckdb.ConversionException,
    duckdb.InvalidInputException,
    duckdb.OutOfRangeException,
    duckdb.ParserException,
)


def _collect(connection: duckdb.DuckDBPyConnection) -> tuple[list[list[str | None]], bool]:
    """Return rows until there are enough, and whether there are more."""
    rows: list[list[str | None]] = []
    characters = 0
    while found := connection.fetchmany(_AT_ONCE):
        for row in found:
            characters += sum(len(value) for value in row if value is not None)
            if len(rows) == ROWS or characters > CHARACTERS:
                return rows, True
            rows.append(list(row))
    return rows, False


def _failed(error: duckdb.Error, seconds: float) -> ConsoleResult:
    # The rest repeats the query, with what was put around it.
    text = str(error).partition("\n\nLINE ")[0].strip()
    return ConsoleResult(
        columns=[],
        more_columns=0,
        rows=[],
        read_at=datetime.now(UTC),
        more_rows=False,
        seconds=seconds,
        error=text,
    )


def answer(
    connection: duckdb.DuckDBPyConnection, checked: str, scans: Mapping[str, Scan]
) -> ConsoleResult:
    """Run a query on tables.

    Args:
        connection: May only read what the tables need.
        checked: What ``check`` returned.
        scans: How to read each table, by its name in the query.
    """
    started = time.perf_counter()
    # All SQL here is from this program, or was checked.
    for name, scan in scans.items():
        connection.execute(
            f"CREATE TEMP VIEW {quote_name(name)} AS SELECT * FROM {written_out(scan)}"  # nosec B608
        )
    try:
        # A subquery, because it gives columns with the same name different ones.
        connection.execute(
            f"CREATE TEMP TABLE found AS SELECT * FROM ({checked}) LIMIT {ROWS + 1}"  # nosec B608
        )
    except _ABOUT_THE_QUERY as exc:
        return _failed(exc, time.perf_counter() - started)
    seconds = time.perf_counter() - started
    columns, total, texts = texts_of(connection, "found", COLUMNS)
    connection.execute(f"SELECT {texts} FROM found")  # nosec B608
    rows, more = _collect(connection)
    return ConsoleResult(
        columns=columns,
        more_columns=total - len(columns),
        rows=rows,
        read_at=datetime.now(UTC),
        more_rows=more,
        seconds=seconds,
        error=None,
    )
