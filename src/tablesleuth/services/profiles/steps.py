"""Profiles columns, from opening the table to keeping the result."""

import asyncio
import json
from collections.abc import Sequence
from typing import Any, Final

import duckdb
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, Snapshot
from tablesleuth.schemas.profiles import ColumnProfile, ProfiledColumn, Profiles
from tablesleuth.services import inspection, library, queries, tasks
from tablesleuth.services.profiles.read import read_profiles
from tablesleuth.services.profiles.store import get_profiles, save_profiles
from tablesleuth.services.queries.subjects import check_length

PROFILE_TABLE: Final = "profile"
PROFILE_FILE: Final = "profile_file"
SECONDS: Final = 600.0

Sessions = async_sessionmaker[AsyncSession]


def _of_table(table_id: int, table_uuid: str, snapshot_id: str) -> tuple[str | int, ...]:
    return ("table", table_id, table_uuid, snapshot_id)


def _of_file(path: str, catalog: str | None, table_id: int | None) -> tuple[str | int | None, ...]:
    return ("file", path, catalog, table_id)


def _pack(columns: Sequence[str]) -> str:
    # In one order, so that the same request twice is one task.
    return json.dumps(sorted(set(columns)), ensure_ascii=False)


async def start_table(
    session: AsyncSession, snapshot: Snapshot, columns: Sequence[str]
) -> BackgroundTask:
    """Queue profiling some columns of a snapshot.

    Raises:
        NotFoundError: The table is not in the library.
        TooLongError: The names are too long.
        QueueUnavailableError: It could not be queued.
    """
    arguments = {"snapshot_id": snapshot.snapshot_id, "columns": _pack(columns)}
    check_length(**arguments)
    return await inspection.start(session, snapshot.table_id, PROFILE_TABLE, **arguments)


async def start_file(
    session: AsyncSession,
    path: str,
    catalog: str | None,
    table_id: int | None,
    columns: Sequence[str],
) -> BackgroundTask:
    """Queue profiling some columns of a Parquet file. See ``queries.start_file``."""
    return await queries.start_file(
        session, PROFILE_FILE, path, catalog, table_id, columns=_pack(columns)
    )


async def profiles_of_table(session: AsyncSession, snapshot: Snapshot) -> Profiles:
    """Return a snapshot's columns, and the profiles that are kept."""
    columns = await inspection.get_columns(session, snapshot)
    subject = _of_table(snapshot.table_id, snapshot.table_uuid, snapshot.snapshot_id)
    return Profiles(
        columns=[ProfiledColumn(name=each.name, type=each.type) for each in columns],
        profiles=await get_profiles(subject),
    )


async def profiles_of_file(path: str, catalog: str | None, table_id: int | None) -> Profiles:
    """Return the profiles of a Parquet file that are kept."""
    return Profiles(columns=[], profiles=await get_profiles(_of_file(path, catalog, table_id)))


async def _read(
    scan: queries.Scan, columns: Sequence[str], reporter: inspection.Reporter
) -> list[ColumnProfile]:
    connection = await queries.open_scan(scan)
    loop = asyncio.get_running_loop()

    def report(done: int, steps: int) -> None:
        # Called in the thread that waits for DuckDB, and waits for the database there too.
        progress = reporter.progress(done, steps, "Reading columns")
        asyncio.run_coroutine_threadsafe(progress, loop).result()

    def work(opened: duckdb.DuckDBPyConnection) -> list[ColumnProfile]:
        return read_profiles(opened, scan, columns, report)

    return await queries.run(connection, work, SECONDS)


async def profile_table(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Profile the columns of the snapshot that a task names, after its deletes.

    Raises:
        ConnectionFailedError: The table can't be reached or read.
        NotFoundError: The table is gone, or no longer has this snapshot.
    """
    scan, snapshot_id = await queries.scan_table_of(sessions, task_id, reporter)
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
        columns = json.loads(task.arguments["columns"])
        entry = await library.get_table(session, task.table_id or 0)
        subject = _of_table(entry.id, library.uuid_of(entry), snapshot_id)
    profiles = await _read(scan, columns, reporter)
    await save_profiles(subject, profiles)
    return {"snapshot_id": snapshot_id, "columns": len(profiles)}


async def profile_file(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Profile the columns of the Parquet file that a task names.

    Raises:
        ConnectionFailedError: The file can't be reached or read.
        NotFoundError: The catalog or table that it is read with is gone.
    """
    scan = await queries.scan_file_of(sessions, task_id)
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
    given = task.arguments
    profiles = await _read(scan, json.loads(given["columns"]), reporter)
    await save_profiles(_of_file(given["path"], given.get("catalog"), task.table_id), profiles)
    return {"columns": len(profiles)}
