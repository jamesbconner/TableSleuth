"""Reads a sample, from opening the table to keeping the rows."""

from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.tables import CatalogSource, read_source
from tablesleuth.services import inspection, library, tasks
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.connections.run import call
from tablesleuth.services.samples import duck
from tablesleuth.services.samples.scans import read_rows, scan_file, scan_table
from tablesleuth.services.samples.store import save_sample
from tablesleuth.services.storage import rules

SAMPLE_TABLE: Final = "sample"
SAMPLE_FILE: Final = "sample_file"
# The database can't index longer ones. S3 allows 1,024 bytes after the bucket.
PATH_BYTES: Final = 2000

Sessions = async_sessionmaker[AsyncSession]


async def start_file(
    session: AsyncSession, path: str, catalog: str | None, table_id: int | None
) -> BackgroundTask:
    """Queue reading the first rows of a Parquet file.

    Args:
        session: Database session.
        path: The file.
        catalog: Read it with this catalog's settings.
        table_id: Read it as the files of this table in the library are read.

    Raises:
        NotFoundError: The table is not in the library, or no file has such a long path.
        QueueUnavailableError: It could not be queued.
    """
    if len(path.encode()) > PATH_BYTES:
        raise NotFoundError("There is no file or folder at this path")
    if table_id is not None:
        await library.get_table(session, table_id)
    arguments = {"path": path, **({"catalog": catalog} if catalog else {})}
    return await tasks.enqueue(session, SAMPLE_FILE, table_id, arguments)


async def _read(scan: duck.Scan, task_id: int, reporter: inspection.Reporter) -> dict[str, Any]:
    await reporter.progress(0, 0, "Reading rows")
    connection = await call("DuckDB", lambda: duck.open_for(scan, rules()))
    sample = await duck.run(connection, lambda opened: read_rows(opened, scan))
    await save_sample(task_id, sample)
    return {"rows": len(sample.rows)}


async def read_table_rows(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Read a few rows of the snapshot that a task names, after its deletes.

    Raises:
        ConnectionFailedError: The table can't be reached or read.
        NotFoundError: The table is gone, or no longer has this snapshot.
    """
    entry, table, snapshot_id = await inspection.open_snapshot(sessions, task_id, reporter)
    scan = await call(entry.name, lambda: scan_table(table, snapshot_id))
    return {"snapshot_id": snapshot_id, **await _read(scan, task_id, reporter)}


async def read_file_rows(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Read the first rows of the Parquet file that a task names.

    Raises:
        ConnectionFailedError: The file can't be reached or read.
        NotFoundError: The catalog or table that it is read with is gone.
    """
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
        source = None
        if task.table_id is not None:
            source = read_source((await library.get_table(session, task.table_id)).source)
    owner = source if isinstance(source, CatalogSource) else None
    path, catalog = task.arguments["path"], task.arguments.get("catalog")
    scan = await call("Parquet", lambda: scan_file(path, catalog, owner))
    return await _read(scan, task_id, reporter)
