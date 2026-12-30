"""Inspects one table, from opening it to keeping what was found."""

import asyncio
from datetime import UTC, datetime
from typing import Any, Final, Protocol

from pyiceberg.manifest import ManifestFile
from pyiceberg.table import Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, Inspection, TrackedTable
from tablesleuth.schemas.tables import read_source
from tablesleuth.schemas.task import LogLevel
from tablesleuth.services import library, tasks
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.connections.run import call
from tablesleuth.services.inspection import iceberg, store
from tablesleuth.services.inspection.facts import pack
from tablesleuth.services.tables import OpenTable, open_table

INSPECT: Final = "inspect"
MANIFESTS_AT_ONCE: Final = 6

Sessions = async_sessionmaker[AsyncSession]


class Reporter(Protocol):
    """Tells the user how far it is."""

    async def progress(self, current: int, total: int, message: str) -> None:
        """Report progress."""

    async def log(self, message: str, level: LogLevel = "info") -> None:
        """Add a line to the log."""


async def start(session: AsyncSession, table_id: int) -> BackgroundTask:
    """Queue an inspection, or return the one that is active.

    Raises:
        NotFoundError: The table is not in the library.
        QueueUnavailableError: It could not be queued.
    """
    await library.get_table(session, table_id)
    return await tasks.enqueue(session, INSPECT, table_id)


async def _list_files(name: str, table: Table, reporter: Reporter) -> tuple[int, bytes]:
    manifests = await call(name, lambda: iceberg.list_manifests(table))
    limit, done = asyncio.Semaphore(MANIFESTS_AT_ONCE), 0

    async def read(manifest: ManifestFile) -> list[dict[str, Any]]:
        nonlocal done
        async with limit:
            files = await call(name, lambda: iceberg.read_manifest(table, manifest))
        done += 1
        await reporter.progress(done, len(manifests), "Listing files")
        return files

    # Unlike gather, a group stops the others when one fails.
    try:
        async with asyncio.TaskGroup() as group:
            reading = [group.create_task(read(each)) for each in manifests]
    except* ConnectionFailedError as errors:
        raise ConnectionFailedError(str(errors.exceptions[0])) from None
    return await asyncio.to_thread(pack, [file for each in reading for file in each.result()])


async def _open(sessions: Sessions, table_id: int) -> tuple[TrackedTable, OpenTable]:
    """Open the table, and keep the result of checking it."""
    async with sessions() as session:
        source = read_source((await library.get_table(session, table_id)).source)
    try:
        opened = await open_table(source)
    except (ConnectionFailedError, NotFoundError) as exc:
        async with sessions() as session:
            await library.save_check(session, table_id, str(exc))
        raise
    async with sessions() as session:
        return await library.save_check(session, table_id, opened.report), opened


async def _keep_files(
    sessions: Sessions, entry: TrackedTable, table: Table, snapshot_id: str, reporter: Reporter
) -> list[str]:
    """Keep the current file list, unless it is known. Returns what could not be read."""
    async with sessions() as session:
        row = await store.snapshot_without_files(session, entry, snapshot_id)
    if row is None:
        await reporter.log("The files of the current snapshot are known already")
        return []
    try:
        files, data = await _list_files(entry.name, table, reporter)
    except ConnectionFailedError as exc:
        return [f"The list of files: {exc}"]
    async with sessions() as session:
        await store.save_files(session, entry, row, files, data)
    await reporter.log(f"Listed {files:,} files")
    return []


async def inspect(sessions: Sessions, task_id: int, reporter: Reporter) -> dict[str, Any]:
    """Inspect the table that a task is about. Every step keeps its own result.

    Args:
        sessions: Opens database sessions.
        task_id: The task, which names the table.
        reporter: Is told how far it is.

    Returns:
        A summary of the result.

    Raises:
        ConnectionFailedError: The table can't be reached.
        NotFoundError: The table is gone.
    """
    started = datetime.now(UTC)
    async with sessions() as session:
        table_id = (await tasks.get_task(session, task_id)).table_id
    if table_id is None:
        raise NotFoundError("This task has no table")

    await reporter.progress(0, 0, "Opening the table")
    entry, opened = await _open(sessions, table_id)
    missing, new, current = opened.report.problems, 0, None
    result = "unreadable"
    if isinstance(opened.table, Table):
        table = opened.table
        history = await asyncio.to_thread(iceberg.read_history, table)
        async with sessions() as session:
            new = await store.save_history(session, entry, history)
        await reporter.log(f"New snapshots: {new:,} of {len(history.snapshots):,}")
        current = history.current
        missing = []
        if current is not None:
            missing = await _keep_files(sessions, entry, table, current, reporter)
        result = "partial" if missing else "complete"
    elif opened.table is not None:
        raise NotFoundError("Delta tables can't be inspected yet")

    for problem in missing:
        await reporter.log(problem, "warning")
    async with sessions() as session:
        session.add(
            Inspection(
                table_id=table_id,
                task_id=task_id,
                result=result,
                missing=missing,
                snapshot_id=current,
                new_snapshots=new,
                started_at=started,
                finished_at=datetime.now(UTC),
            )
        )
        await session.commit()
    return {"result": result, "new_snapshots": new}
