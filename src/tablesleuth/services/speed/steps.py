"""Speed tests, from choosing two versions to keeping the result."""

import asyncio
from typing import Any, Final

import duckdb
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, Snapshot, SpeedTest
from tablesleuth.schemas.speed import (
    USUAL_RUNS,
    SpeedColumn,
    SpeedInputs,
    SpeedRequest,
    SpeedResults,
)
from tablesleuth.services import console, inspection, library, queries, tasks
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.queries.subjects import check_length
from tablesleuth.services.speed.kinds import KINDS, OWN_NAME
from tablesleuth.services.speed.measure import measure

SPEED_TEST: Final = "speed_test"
SECONDS: Final = 600.0
SHOWN: Final = 50

Sessions = async_sessionmaker[AsyncSession]


class WrongQueryError(Exception):
    """There is no such query. The message is safe to show."""


def _check_inputs(request: SpeedRequest) -> None:
    kind = KINDS.get(request.kind)
    if kind is None:
        raise WrongQueryError("There is no such kind of speed test")
    for wanted, given, name in (
        (not kind.has_sql, request.column, "column"),
        (kind.has_condition, request.comparison, "condition"),
        (kind.has_sql, request.sql, "query"),
    ):
        if wanted != (given is not None):
            raise WrongQueryError(f"This kind of test {'needs a' if wanted else 'has no'} {name}")


async def _checked(sql: str) -> str:
    """Return what of the user's own query may run. It has the same rules as the SQL page."""
    console.check_enabled()
    return await asyncio.to_thread(console.check, sql, [OWN_NAME])


async def start(
    session: AsyncSession, before: Snapshot, after: Snapshot, request: SpeedRequest
) -> BackgroundTask:
    """Queue a speed test of two snapshots of a table.

    Raises:
        NotFoundError: The table no longer has one of them.
        WrongQueryError: The kind doesn't exist, or something is missing or not wanted for it.
        TurnedOffError: It is the user's own query, and those are turned off.
        RefusedError: The user's own query may not run.
        TooLongError: The column and value, or the query, are too long.
        QueueUnavailableError: It could not be queued.
    """
    _check_inputs(request)
    if request.sql is not None:
        await _checked(request.sql)
    for each in (before, after):
        if not each.in_table:
            raise NotFoundError(f"The table no longer has version {each.snapshot_id}")
    arguments = {
        "before": before.snapshot_id,
        "after": after.snapshot_id,
        **request.model_dump(exclude_none=True, exclude={"runs"}),
        "runs": str(request.runs),
    }
    check_length(**arguments)
    return await inspection.start(session, before.table_id, SPEED_TEST, **arguments)


async def columns_of(session: AsyncSession, before: Snapshot, after: Snapshot) -> list[SpeedColumn]:
    """Return the columns that two snapshots both have, with their types in the second."""
    old = {each.name for each in await inspection.get_columns(session, before)}
    new = await inspection.get_columns(session, after)
    return [SpeedColumn.model_validate(each) for each in new if each.name in old]


async def list_tests(session: AsyncSession, table_id: int) -> list[SpeedTest]:
    """Return the newest speed tests of the table that is at its place now.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    found = await session.scalars(
        select(SpeedTest)
        .join(Snapshot, SpeedTest.after_row == Snapshot.id)
        .where(SpeedTest.table_id == table_id, Snapshot.table_uuid == library.uuid_of(table))
        .order_by(SpeedTest.id.desc())
        .limit(SHOWN)
    )
    return list(found)


async def run_test(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Run the speed test that a task describes, and keep the result.

    Raises:
        ConnectionFailedError: The table can't be reached or read, or not with this query.
        TurnedOffError: It is the user's own query, and those are turned off.
        NotFoundError: The table is gone, or no longer has one of the snapshots.
    """
    before, after = await queries.scan_versions_of(sessions, task_id, reporter, "before", "after")
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
    given, table_id = task.arguments, task.table_id or 0
    # A task from before an update of TableSleuth doesn't say.
    runs = int(given.get("runs", USUAL_RUNS))
    kind = KINDS[given["kind"]]
    inputs = SpeedInputs.model_validate(
        {name: given[name] for name in SpeedInputs.model_fields if name in given}
    )

    asked = inputs
    if inputs.sql is None:
        connection = await queries.open_scan(before, cached=False)
    else:
        # Again, because this is where it counts.
        asked = inputs.model_copy(update={"sql": await _checked(inputs.sql)})
        connection = await queries.open_together([before, after], cached=False)

    def work(opened: duckdb.DuckDBPyConnection, report: queries.Report) -> SpeedResults:
        return measure(opened, (before, after), kind, asked, runs, report)

    results = await queries.work_on(connection, work, reporter, "Running the query", SECONDS)
    # Without values that the user wrote, which can be from the table.
    about = f": {inputs.column}" if inputs.column else ""
    await reporter.log(f"{kind.label}{about}, {runs} runs for each version")
    for each, measured in (("before", results.before), ("after", results.after)):
        await reporter.log(
            f"Version {given[each]}: middle time {measured.median_ms:,.1f} ms, "
            f"{measured.bytes:,} bytes read"
        )
    async with sessions() as session:
        rows = [
            (await inspection.get_snapshot(session, table_id, given[each])).id
            for each in ("before", "after")
        ]
        test = SpeedTest(
            table_id=table_id,
            before_row=rows[0],
            after_row=rows[1],
            kind=kind.name,
            inputs=inputs.model_dump(exclude_none=True),
            results=results.model_dump(exclude_computed_fields=True),
            engine=f"DuckDB {duckdb.__version__}",
        )
        session.add(test)
        await session.commit()
        return {"speed_test_id": test.id}
