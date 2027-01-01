"""Checks what can be skipped in a file, from finding it to keeping the result."""

from typing import Any, Final

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.skipping import SkipCheck, SkipRequest
from tablesleuth.services import inspection, queries, tasks
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.skipping.check import check

CHECK_FILE: Final = "check_file"
SECONDS: Final = 120.0

Sessions = async_sessionmaker[AsyncSession]


async def start(
    session: AsyncSession, path: str, catalog: str | None, table_id: int | None, wanted: SkipRequest
) -> BackgroundTask:
    """Queue a check of a Parquet file. See ``queries.start_file``."""
    return await queries.start_file(
        session, CHECK_FILE, path, catalog, table_id, **wanted.model_dump()
    )


async def get_check(session: AsyncSession, task_id: int) -> SkipCheck:
    """Return what a task found.

    Raises:
        NotFoundError: There is no such task, or it found nothing.
    """
    task = await session.get(BackgroundTask, task_id)
    if task is None or task.task_type != CHECK_FILE:
        raise NotFoundError("There is no such check")
    try:
        return SkipCheck.model_validate(task.result_summary)
    except ValidationError:
        raise NotFoundError("This check has no result") from None


async def check_file(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Check the Parquet file that a task names.

    Raises:
        ConnectionFailedError: The file can't be read, or has no such column or value.
        NotFoundError: The catalog or table that it is read with is gone.
    """
    scan = await queries.scan_file_of(sessions, task_id)
    async with sessions() as session:
        given = (await tasks.get_task(session, task_id)).arguments
    await reporter.progress(0, 0, "Reading indexes")
    connection = await queries.open_scan(scan)
    found = await queries.run(
        connection, lambda opened: check(opened, scan, given["column"], given["value"]), SECONDS
    )
    await reporter.log(f"Rows that have to be read: {found.rows_left:,} of {found.rows:,}")
    return found.model_dump()
