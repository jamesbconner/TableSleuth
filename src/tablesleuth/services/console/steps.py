"""The console, from a request to its result."""

import asyncio
from collections.abc import Sequence
from typing import Any, Final

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.config import settings
from tablesleuth.db import BackgroundTask, ConsoleQuery
from tablesleuth.schemas.console import ConsoleRequest, ConsoleResult, ConsoleTable
from tablesleuth.services import inspection, kept, queries, tasks
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.console.answer import ROWS, answer
from tablesleuth.services.console.check import check

RUN_QUERY: Final = "run_query"
SECONDS: Final = 120
SHOWN: Final = 50
_KIND: Final = "console"

Sessions = async_sessionmaker[AsyncSession]

__all__ = [
    "ROWS",
    "RUN_QUERY",
    "SECONDS",
    "TurnedOffError",
    "check_enabled",
    "get_result",
    "list_queries",
    "run_query",
    "start",
]


class TurnedOffError(Exception):
    """The console is off. The message is safe to show."""


def check_enabled() -> None:
    """Raise TurnedOffError unless queries of the user's own are allowed."""
    if not settings.sql_console:
        raise TurnedOffError("The SQL console is turned off")


async def list_queries(session: AsyncSession) -> Sequence[ConsoleQuery]:
    """Return the last queries, newest first, or none while the console is off."""
    if not settings.sql_console:
        return []
    found = await session.scalars(
        select(ConsoleQuery).order_by(ConsoleQuery.id.desc()).limit(SHOWN)
    )
    return found.all()


async def start(session: AsyncSession, request: ConsoleRequest) -> BackgroundTask:
    """Check a query, and queue it.

    Raises:
        TurnedOffError: The console is off.
        RefusedError: The query may not run.
        NotFoundError: A table or version is not in the library.
        QueueUnavailableError: It could not be queued.
    """
    check_enabled()
    await asyncio.to_thread(check, request.sql, [each.name for each in request.tables])
    for each in request.tables:
        await inspection.get_snapshot(session, each.table_id, each.snapshot_id)
    query = ConsoleQuery(sql=request.sql, tables=[each.model_dump() for each in request.tables])
    session.add(query)
    await session.flush()
    newest = select(ConsoleQuery.id).order_by(ConsoleQuery.id.desc()).limit(SHOWN)
    await session.execute(delete(ConsoleQuery).where(ConsoleQuery.id.not_in(newest)))
    query_id = query.id
    await session.commit()
    # The text can be too long for a task.
    return await tasks.enqueue(session, RUN_QUERY, None, {"query_id": str(query_id)})


async def _scans(
    sessions: Sessions, chosen: Sequence[ConsoleTable], reporter: inspection.Reporter
) -> dict[str, queries.Scan]:
    """Return how to read each table, by its name in the query."""
    found: dict[tuple[int, str], queries.Scan] = {}
    # Two versions of a table are found by opening it once.
    for table_id in dict.fromkeys(each.table_id for each in chosen):
        ids = list(dict.fromkeys(each.snapshot_id for each in chosen if each.table_id == table_id))
        scans = await queries.scan_versions(sessions, table_id, ids, reporter)
        found |= {(table_id, name): scan for name, scan in zip(ids, scans, strict=True)}
    return {each.name: found[each.table_id, each.snapshot_id] for each in chosen}


async def run_query(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Run the query that a task names, and keep its rows for an hour.

    Raises:
        TurnedOffError: The console is off.
        ConnectionFailedError: The query may not run or failed, or a table can't be read.
        NotFoundError: The query, a table or a version is gone.
    """
    check_enabled()
    async with sessions() as session:
        query_id = int((await tasks.get_task(session, task_id)).arguments["query_id"])
        query = await session.get(ConsoleQuery, query_id)
    if query is None:
        raise NotFoundError("This query is no longer kept")
    chosen = [ConsoleTable.model_validate(each) for each in query.tables]
    # Again, because this is where it counts.
    checked = await asyncio.to_thread(check, query.sql, [each.name for each in chosen])
    scans = await _scans(sessions, chosen, reporter)
    connection = await queries.open_together(list(scans.values()))
    await reporter.progress(0, 0, "Running the query")
    result = await queries.run(connection, lambda opened: answer(opened, checked, scans), SECONDS)
    await kept.keep(_KIND, task_id, result)
    if result.error is not None:
        # The reason can have values from the tables, so it is only in what is kept for an hour.
        raise ConnectionFailedError("DuckDB could not run this query")
    await reporter.log(f"Rows in the result: {len(result.rows):,}")
    return {"rows": len(result.rows)}


async def get_result(task_id: int) -> ConsoleResult | None:
    """Return the rows of a query, or nothing when they are gone or the console is off."""
    return await kept.find(_KIND, task_id, ConsoleResult) if settings.sql_console else None
