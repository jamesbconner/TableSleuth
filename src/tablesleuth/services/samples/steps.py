"""Reads a sample, from opening the table to keeping the rows."""

from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.services import inspection, queries
from tablesleuth.services.samples.rows import read_rows
from tablesleuth.services.samples.store import save_sample

SAMPLE_TABLE: Final = "sample"
SAMPLE_FILE: Final = "sample_file"
SECONDS: Final = 120.0

Sessions = async_sessionmaker[AsyncSession]


async def _read(scan: queries.Scan, task_id: int, reporter: inspection.Reporter) -> dict[str, Any]:
    await reporter.progress(0, 0, "Reading rows")
    connection = await queries.open_scan(scan)
    sample = await queries.run(connection, lambda opened: read_rows(opened, scan), SECONDS)
    await save_sample(task_id, sample)
    await reporter.log(f"Rows read: {len(sample.rows):,}")
    return {"rows": len(sample.rows)}


async def read_table_rows(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Read a few rows of the snapshot that a task names, after its deletes.

    Raises:
        ConnectionFailedError: The table can't be reached or read.
        NotFoundError: The table is gone, or no longer has this snapshot.
    """
    scan, snapshot_id = await queries.scan_table_of(sessions, task_id, reporter)
    return {"snapshot_id": snapshot_id, **await _read(scan, task_id, reporter)}


async def read_file_rows(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Read the first rows of the Parquet file that a task names.

    Raises:
        ConnectionFailedError: The file can't be reached or read.
        NotFoundError: The catalog or table that it is read with is gone.
    """
    return await _read(await queries.scan_file_of(sessions, task_id), task_id, reporter)
