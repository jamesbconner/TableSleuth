"""Runs the same query on two versions of a table, and measures it.

The first run on each version is not counted, because it took up to 2.7 times as long as the next
ones. The versions take turns, so that a slow moment of the computer or the network hits both.
"""

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from statistics import median_low
from typing import Any, Final

import duckdb

from tablesleuth.schemas.speed import Measured, SpeedInputs, SpeedResults
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import (
    Report,
    Scan,
    check_value,
    is_simple,
    quote_name,
    written_out,
)
from tablesleuth.services.speed.kinds import OWN_NAME, Kind

# About the query and the names in it.
_ABOUT_NAMES: Final = (duckdb.BinderException, duckdb.CatalogException, duckdb.ParserException)
# These can repeat a value from the table.
_ABOUT_VALUES: Final = (
    duckdb.ConversionException,
    duckdb.InvalidInputException,
    duckdb.OutOfRangeException,
)


@dataclass(frozen=True)
class _Reads:
    files: int | None
    row_groups: int | None
    bytes: int
    requests: int


@dataclass
class _Version:
    # The one to measure, and the one that gives its result in two numbers.
    query: str
    counting: str
    arguments: list[Any]
    answer: tuple[int, int | None] = (0, None)
    times: list[float] = field(default_factory=list)
    reads: list[_Reads] = field(default_factory=list)


def _own(scan: Scan, sql: str) -> _Version:
    """Put a user's own query, which was checked, on top of a version."""
    table = f"WITH {OWN_NAME} AS NOT MATERIALIZED (SELECT * FROM {written_out(scan)})"  # nosec B608
    return _Version(
        # Just this, because counting could leave out some of the work, such as sorting.
        f"{table} SELECT * FROM ({sql})",  # nosec B608
        f"{table} SELECT count(*), sum(hash(found)) FROM ({sql}) found",  # nosec B608
        [],
    )


def _prepare(
    connection: duckdb.DuckDBPyConnection, scan: Scan, kind: Kind, inputs: SpeedInputs
) -> _Version:
    if inputs.sql is not None:
        return _own(scan, inputs.sql)
    described = connection.execute(
        f"DESCRIBE SELECT * FROM {scan.function}",  # nosec B608
        scan.arguments,
    ).fetchall()
    types = {str(name): str(of_type) for name, of_type, *_ in described}
    if inputs.column is None or kind.query is None or inputs.column not in types:
        raise ConnectionFailedError(f"One of the versions has no column {inputs.column}")
    column = quote_name(inputs.column)
    # Each version's own type, because a column can have become wider in between.
    of_type = types[inputs.column]
    query = kind.query(scan.function, column, of_type)
    if inputs.comparison is None or inputs.value is None:
        return _Version(query, query, scan.arguments)
    if not is_simple(of_type):
        raise ConnectionFailedError("Rows can't be found by a column of this type")
    check_value(connection, of_type, inputs.value)
    where = f"WHERE {column} {inputs.comparison} CAST(? AS {of_type})"
    query = query.replace("{where}", where)
    return _Version(query, query, [*scan.arguments, inputs.value])


def _nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("children", []):
        yield from _nodes(child)


def _sum(values: list[Any]) -> int | None:
    """Add up what each scan says, unless one says nothing."""
    return None if None in values else sum(int(value) for value in values)


def _read_plan(plan: dict[str, Any]) -> _Reads:
    # There is no scan when DuckDB sees beforehand that nothing can match.
    if "operator" not in plan:
        raise ConnectionFailedError("There is nothing to measure in this query")
    scans = [
        node
        for operator in plan["operator"]
        for node in _nodes(operator)
        if node["type"] == "TABLE_SCAN"
    ]
    return _Reads(
        files=_sum([node["extra_info"].get("Total Files Read") for node in scans]),
        row_groups=_sum([node.get("row_groups_scanned") for node in scans]),
        bytes=plan["io"]["total_bytes_read"],
        requests=plan["io"]["total_read_operations"],
    )


def _run(connection: duckdb.DuckDBPyConnection, version: _Version) -> None:
    started = time.perf_counter()
    found = connection.execute(
        f"EXPLAIN (ANALYZE, FORMAT json) {version.query}", version.arguments
    ).fetchall()
    version.times.append((time.perf_counter() - started) * 1000)
    version.reads.append(_read_plan(json.loads(found[0][-1])))


def _middle(values: list[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    # One that was counted, and not the mean of two.
    return median_low(known) if len(known) == len(values) else None


def _summary(version: _Version) -> Measured:
    reads = version.reads
    return Measured(
        times_ms=[round(each, 1) for each in version.times],
        files=_middle([each.files for each in reads]),
        row_groups=_middle([each.row_groups for each in reads]),
        bytes=_middle([each.bytes for each in reads]) or 0,
        requests=_middle([each.requests for each in reads]) or 0,
        answer=version.answer[0],
    )


def _explained(error: duckdb.Error, sql: str | None) -> Exception:
    """Return why the user's own query failed. Values from the table can't be in it."""
    if sql is None:
        return error
    if isinstance(error, _ABOUT_VALUES):
        return ConnectionFailedError("A value in the table doesn't fit this query")
    if not isinstance(error, _ABOUT_NAMES):
        return error
    # The rest repeats the query, with what was put around it.
    text = " ".join(str(error).partition("LINE ")[0].split())
    return ConnectionFailedError(f"DuckDB can't run the query. {text}".rstrip(".!"))


def measure(
    connection: duckdb.DuckDBPyConnection,
    scans: tuple[Scan, Scan],
    kind: Kind,
    inputs: SpeedInputs,
    runs: int,
    report: Report,
) -> SpeedResults:
    """Run a query on two versions of a table, taking turns.

    Args:
        connection: Can read both.
        scans: The version before, and the one after.
        kind: Which query.
        inputs: The column and condition it is about.
        runs: How often each version is measured.
        report: Told how many runs are done.

    Raises:
        ConnectionFailedError: This query can't be run on both.
    """
    try:
        return _measure(connection, scans, kind, inputs, runs, report)
    except duckdb.Error as exc:
        raise _explained(exc, inputs.sql) from None


def _measure(
    connection: duckdb.DuckDBPyConnection,
    scans: tuple[Scan, Scan],
    kind: Kind,
    inputs: SpeedInputs,
    runs: int,
    report: Report,
) -> SpeedResults:
    before, after = (_prepare(connection, scan, kind, inputs) for scan in scans)
    steps = 2 * (runs + 1)
    # The run that isn't counted also gets the result, which a measured one doesn't return.
    for done, version in enumerate((before, after)):
        report(done, steps)
        [answer] = connection.execute(version.counting, version.arguments).fetchall()
        version.answer = answer[:2]
    for turn in range(runs):
        pair = (before, after) if turn % 2 == 0 else (after, before)
        for place, version in enumerate(pair):
            report(2 * (turn + 1) + place, steps)
            _run(connection, version)
    return SpeedResults(
        before=_summary(before), after=_summary(after), same_answer=before.answer == after.answer
    )
