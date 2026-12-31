"""Finds the table version or Parquet file that a task reads rows of."""

import asyncio
from collections.abc import Callable
from typing import Final

import duckdb
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.tables import CatalogSource, read_source
from tablesleuth.services import inspection, library, tasks
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.connections.run import call
from tablesleuth.services.queries import duck
from tablesleuth.services.queries.scans import scan_file, scan_table
from tablesleuth.services.storage import rules

# The database can't index longer ones. S3 allows 1,024 bytes after the bucket.
PATH_BYTES: Final = 2000
ARGUMENT_BYTES: Final = 2300

Sessions = async_sessionmaker[AsyncSession]
# Told how many steps are done, of how many.
Report = Callable[[int, int], None]


class TooLongError(Exception):
    """What a task has to know is too long to be recorded. The message is safe to show."""


def check_length(**arguments: str) -> None:
    """Check that a task's arguments fit into the database's index.

    Raises:
        TooLongError: They don't.
    """
    if sum(len(value.encode()) for value in arguments.values()) > ARGUMENT_BYTES:
        raise TooLongError("These names and values are too long together")


async def start_file(
    session: AsyncSession,
    task_type: str,
    path: str,
    catalog: str | None,
    table_id: int | None,
    **others: str,
) -> BackgroundTask:
    """Queue a task that reads rows of a Parquet file.

    Args:
        session: Database session.
        task_type: Which task.
        path: The file.
        catalog: Read it with this catalog's settings.
        table_id: Read it as the files of this table in the library are read.
        others: What else the task has to know.

    Raises:
        NotFoundError: The table is not in the library, or no file has such a long path.
        TooLongError: The other arguments are too long.
        QueueUnavailableError: It could not be queued.
    """
    if len(path.encode()) > PATH_BYTES:
        raise NotFoundError("There is no file or folder at this path")
    if table_id is not None:
        await library.get_table(session, table_id)
    arguments = {"path": path, **({"catalog": catalog} if catalog else {})}
    if others:
        check_length(**arguments, **others)
    return await tasks.enqueue(session, task_type, table_id, {**arguments, **others})


async def scan_table_of(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> tuple[duck.Scan, str]:
    """Return how to read the snapshot that a task names, after its deletes, and which it is.

    Raises:
        ConnectionFailedError: The table can't be reached or read.
        NotFoundError: The table is gone, or no longer has this snapshot.
    """
    entry, table, snapshot_id = await inspection.open_snapshot(sessions, task_id, reporter)
    return await call(entry.name, lambda: scan_table(table, snapshot_id)), snapshot_id


async def scan_versions_of(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter, *names: str
) -> list[duck.Scan]:
    """Return how to read each snapshot of one table that a task names.

    Raises:
        ConnectionFailedError: The table can't be reached or read.
        NotFoundError: The table is gone, or no longer has one of these snapshots.
    """
    entry, table, ids = await inspection.open_snapshots(sessions, task_id, reporter, *names)
    return await call(entry.name, lambda: [scan_table(table, each) for each in ids])


async def scan_versions(
    sessions: Sessions, table_id: int, snapshot_ids: list[str], reporter: inspection.Reporter
) -> list[duck.Scan]:
    """Return how to read snapshots of a table in the library.

    Raises:
        ConnectionFailedError: The table can't be reached or read.
        NotFoundError: The table is gone, or no longer has one of these snapshots.
    """
    entry, table = await inspection.open_versions(sessions, table_id, snapshot_ids, reporter)
    return await call(entry.name, lambda: [scan_table(table, each) for each in snapshot_ids])


async def scan_file_of(sessions: Sessions, task_id: int) -> duck.Scan:
    """Return how to read the Parquet file that a task names.

    Raises:
        ConnectionFailedError: The file can't be reached.
        NotFoundError: The catalog or table that it is read with is gone.
    """
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
        source = None
        if task.table_id is not None:
            source = read_source((await library.get_table(session, task.table_id)).source)
    owner = source if isinstance(source, CatalogSource) else None
    path, catalog = task.arguments["path"], task.arguments.get("catalog")
    return await call("Parquet", lambda: scan_file(path, catalog, owner))


async def open_scan(scan: duck.Scan, *, cached: bool = True) -> duckdb.DuckDBPyConnection:
    """Open a connection that can read this and nothing else. See ``duck.open_for``.

    Raises:
        ConnectionFailedError: There is no way to sign in.
    """
    return await call("DuckDB", lambda: duck.open_for(scan, rules(), cached=cached))


async def open_together(scans: list[duck.Scan]) -> duckdb.DuckDBPyConnection:
    """Open a connection for several tables. See ``duck.open_for_all``.

    Raises:
        ConnectionFailedError: There is no way to sign in.
    """
    return await call("DuckDB", lambda: duck.open_for_all(scans, rules()))


async def work_on[T](
    scan: duck.Scan,
    work: Callable[[duckdb.DuckDBPyConnection, Report], T],
    reporter: inspection.Reporter,
    message: str,
    seconds: float,
    *,
    cached: bool = True,
) -> T:
    """Run queries in a thread, and show how far they are.

    Args:
        scan: What the connection may read. Other versions of the same table are included.
        work: Runs the queries.
        reporter: Told how many steps are done.
        message: What is being done.
        seconds: How long all of them may take.
        cached: Whether a query may use what an earlier one read.

    Raises:
        ConnectionFailedError: They failed or took too long.
    """
    connection = await open_scan(scan, cached=cached)
    loop = asyncio.get_running_loop()

    def report(done: int, steps: int) -> None:
        # Called in the thread that waits for DuckDB, and waits for the database there too.
        progress = reporter.progress(done, steps, message)
        asyncio.run_coroutine_threadsafe(progress, loop).result()

    return await duck.run(connection, lambda opened: work(opened, report), seconds)
