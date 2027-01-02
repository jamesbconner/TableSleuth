"""Reads a sample, from opening the table to keeping the rows."""

import json
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.schemas.samples import SampleRequest
from tablesleuth.services import inspection, queries, tasks
from tablesleuth.services.samples.rows import read_rows
from tablesleuth.services.samples.store import save_sample

SAMPLE_TABLE: Final = "sample"
SAMPLE_FILE: Final = "sample_file"
SECONDS: Final = 120.0

Sessions = async_sessionmaker[AsyncSession]


def arguments_for(request: SampleRequest) -> dict[str, str]:
    """Return what a task has to know to read a sample.

    Raises:
        TooLongError: The names of the columns are too long together.
    """
    arguments = {"rows": str(request.rows)}
    if request.columns is not None:
        # The same column twice would only be the same again.
        arguments["columns"] = json.dumps(list(dict.fromkeys(request.columns)), ensure_ascii=False)
    try:
        queries.check_length(**arguments)
    except queries.TooLongError:
        raise queries.TooLongError(
            "The names of these columns are too long together. Choose fewer, or all"
        ) from None
    return arguments


async def _read(
    sessions: Sessions, scan: queries.Scan, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    async with sessions() as session:
        arguments = (await tasks.get_task(session, task_id)).arguments
    count, names = int(arguments["rows"]), arguments.get("columns")
    chosen = None if names is None else json.loads(names)
    await reporter.progress(0, 0, "Reading rows")
    connection = await queries.open_scan(scan)
    sample = await queries.run(
        connection, lambda opened: read_rows(opened, scan, count, chosen), SECONDS
    )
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
    return {"snapshot_id": snapshot_id, **await _read(sessions, scan, task_id, reporter)}


async def read_file_rows(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Read the first rows of the Parquet file that a task names.

    Raises:
        ConnectionFailedError: The file can't be reached or read.
        NotFoundError: The catalog or table that it is read with is gone.
    """
    scan = await queries.scan_file_of(sessions, task_id)
    return await _read(sessions, scan, task_id, reporter)
