"""Compares rows, from choosing two versions to keeping what was found."""

import asyncio
import json
from typing import Any, Final

import duckdb
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, Snapshot
from tablesleuth.schemas.row_changes import RowChanges, RowChangesRequest
from tablesleuth.services import inspection, kept, library, queries, tasks
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.row_changes.compare import Side, compare
from tablesleuth.services.storage import rules

COMPARE_ROWS: Final = "compare_rows"
SECONDS: Final = 600.0
# To find the rows, to count the columns that changed, and to get a few rows.
TIMES: Final = 3

_KIND: Final = "row_changes"

Sessions = async_sessionmaker[AsyncSession]


async def start(
    session: AsyncSession, before: Snapshot, after: Snapshot, request: RowChangesRequest
) -> BackgroundTask:
    """Queue comparing the rows of two snapshots of a table.

    Raises:
        NotFoundError: The table no longer has one of them.
        TooLongError: The names of the columns are too long together.
        QueueUnavailableError: It could not be queued.
    """
    for each in (before, after):
        if not each.in_table:
            raise NotFoundError(f"The table no longer has version {each.snapshot_id}")
    arguments = {"before": before.snapshot_id, "after": after.snapshot_id}
    if request.key:
        arguments["key"] = json.dumps(list(dict.fromkeys(request.key)), ensure_ascii=False)
    queries.check_length(**arguments)
    return await inspection.start(session, before.table_id, COMPARE_ROWS, **arguments)


async def get_row_changes(task_id: int) -> RowChanges | None:
    """Return what a task found, or nothing when it is gone."""
    return await kept.find(_KIND, task_id, RowChanges)


def _names(paths: list[str] | None, report: dict[str, Any]) -> list[str] | None:
    """Return the names that DuckDB should have for some of a table's files."""
    if paths is None:
        return None
    files = [{"path": path, "format": "PARQUET"} for path in paths]
    inspection.with_addresses(files, report)
    return [rules().resolve(file["address"]) for file in files]


async def _choose_files(
    sessions: Sessions, table_id: int, versions: list[str]
) -> list[list[str] | None]:
    """Return the names of the files to read of each version, or None for all of them."""
    async with sessions() as session:
        table = await library.get_table(session, table_id)
        before, after = [
            await inspection.get_snapshot(session, table_id, each) for each in versions
        ]
        lists = [await inspection.get_files(session, each) for each in (before, after)]
        changes = await inspection.get_schema_changes(session, before, after)
    old, new = lists
    if old is None or new is None:
        raise ConnectionFailedError("The files of both versions have to be listed first")
    files = await asyncio.to_thread(inspection.files_to_read, old, new, changes)
    return [_names(paths, table.report) for paths in (files.before, files.after)]


async def compare_rows(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Find the rows that changed between the two versions that a task names.

    Raises:
        ConnectionFailedError: The table can't be reached or read, or not compared.
        NotFoundError: The table is gone, or no longer has one of the snapshots.
    """
    scans = await queries.scan_versions_of(sessions, task_id, reporter, "before", "after")
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
    given, table_id = task.arguments, task.table_id or 0
    files = await _choose_files(sessions, table_id, [given["before"], given["after"]])
    key = json.loads(given.get("key", "[]"))
    before, after = (Side(scan, names) for scan, names in zip(scans, files, strict=True))

    def work(opened: duckdb.DuckDBPyConnection, report: queries.Report) -> RowChanges:
        return compare(opened, before, after, key, report)

    connection = await queries.open_scan(scans[0])
    found = await queries.work_on(connection, work, reporter, "Comparing the rows", SECONDS)
    await kept.keep(_KIND, task_id, found)
    return {"added": found.added, "removed": found.removed, "changed": found.changed}
