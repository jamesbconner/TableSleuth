"""Runs the same query on two versions of a table, and measures it.

The first run on each version is not counted, because it took up to 2.7 times as long as the next
ones. The versions take turns, so that a slow moment of the computer or the network hits both.
"""

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Any, Final

import duckdb

from tablesleuth.schemas.speed import Measured, SpeedInputs, SpeedResults
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import NUMBER, Report, Scan, is_simple, quote_name
from tablesleuth.services.speed.kinds import Kind

COUNTED: Final = 5
RUNS: Final = COUNTED + 1


@dataclass(frozen=True)
class _Reads:
    files: int | None
    row_groups: int | None
    bytes: int
    requests: int


@dataclass
class _Version:
    query: str
    arguments: list[Any]
    answer: tuple[int, int | None] = (0, None)
    times: list[float] = field(default_factory=list)
    reads: list[_Reads] = field(default_factory=list)


def _check_value(connection: duckdb.DuckDBPyConnection, kind: str, value: str) -> None:
    """Refuse a value that DuckDB would round, or can't read as this type."""
    [found] = connection.execute(
        f"SELECT CAST(TRY_CAST(? AS {kind}) AS VARCHAR), "  # nosec B608
        "TRY_CAST(? AS DATE) = TRY_CAST(? AS TIMESTAMP)",
        [value] * 3,
    ).fetchall()
    text, is_day = found
    same = text is not None and (kind != "DATE" or bool(is_day))
    if same and NUMBER.fullmatch(kind) and kind not in ("FLOAT", "DOUBLE"):
        try:
            same = Decimal(value.strip()) == Decimal(text)
        except InvalidOperation:
            same = False
    if not same:
        raise ConnectionFailedError(f"The value is not one that a {kind} column can have")


def _prepare(
    connection: duckdb.DuckDBPyConnection, scan: Scan, kind: Kind, inputs: SpeedInputs
) -> _Version:
    described = connection.execute(
        f"DESCRIBE SELECT * FROM {scan.function}",  # nosec B608
        scan.arguments,
    ).fetchall()
    types = {str(name): str(of_type) for name, of_type, *_ in described}
    if inputs.column not in types:
        raise ConnectionFailedError(f"One of the versions has no column {inputs.column}")
    column = quote_name(inputs.column)
    query = kind.query(scan.function, column)
    if inputs.comparison is None or inputs.value is None:
        return _Version(query, scan.arguments)
    # Each version's own type, because a column can have become wider in between.
    of_type = types[inputs.column]
    if not is_simple(of_type):
        raise ConnectionFailedError("Rows can't be found by a column of this type")
    _check_value(connection, of_type, inputs.value)
    where = f"WHERE {column} {inputs.comparison} CAST(? AS {of_type})"
    return _Version(query.replace("{where}", where), [*scan.arguments, inputs.value])


def _nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("children", []):
        yield from _nodes(child)


def _sum(values: list[Any]) -> int | None:
    """Add up what each scan says, unless one says nothing."""
    return None if None in values else sum(int(value) for value in values)


def _read_plan(plan: dict[str, Any]) -> _Reads:
    # There is no scan when DuckDB sees beforehand that nothing can match.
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
    # Not the mean of two, because there is an odd number of runs.
    return int(median(known)) if len(known) == len(values) else None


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


def measure(
    connection: duckdb.DuckDBPyConnection,
    scans: tuple[Scan, Scan],
    kind: Kind,
    inputs: SpeedInputs,
    report: Report,
) -> SpeedResults:
    """Run a query on two versions of a table, taking turns.

    Args:
        connection: Can read both.
        scans: The version before, and the one after.
        kind: Which query.
        inputs: The column and condition it is about.
        report: Told how many runs are done.

    Raises:
        ConnectionFailedError: This query can't be run on both.
    """
    before, after = (_prepare(connection, scan, kind, inputs) for scan in scans)
    steps = 2 * RUNS
    # The run that isn't counted also gets the result, which a measured one doesn't return.
    for done, version in enumerate((before, after)):
        report(done, steps)
        [version.answer] = connection.execute(version.query, version.arguments).fetchall()
    for turn in range(COUNTED):
        pair = (before, after) if turn % 2 == 0 else (after, before)
        for place, version in enumerate(pair):
            report(2 * (turn + 1) + place, steps)
            _run(connection, version)
    return SpeedResults(
        before=_summary(before), after=_summary(after), same_answer=before.answer == after.answer
    )
