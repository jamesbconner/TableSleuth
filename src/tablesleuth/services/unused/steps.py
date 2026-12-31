"""Looks for unused files, from opening the table to keeping the result."""

import asyncio
from datetime import UTC, datetime
from typing import Any, Final

from pyiceberg.table import Table
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, TaskStatus
from tablesleuth.schemas.tables import read_source
from tablesleuth.schemas.unused import UnusedFile, UnusedFiles
from tablesleuth.services import inspection, library
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.connections.run import call
from tablesleuth.services.findings import commands_for
from tablesleuth.services.tables import open_table
from tablesleuth.services.unused import find

FIND_UNUSED: Final = "find_unused_files"
# Storage gives a thousand names at a time, so a large folder takes minutes.
LIST_SECONDS: Final = 1800.0
# The result is kept with the task, which is sent whenever tasks are listed.
FILES_SHOWN: Final = 100

Sessions = async_sessionmaker[AsyncSession]


async def start(session: AsyncSession, table_id: int) -> BackgroundTask:
    """Queue looking for the unused files of a table. See ``inspection.start``."""
    return await inspection.start(session, table_id, FIND_UNUSED)


async def latest(session: AsyncSession, table_id: int) -> UnusedFiles | None:
    """Return what was found last, or None when nobody has looked at this table yet.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    summary = await session.scalar(
        select(BackgroundTask.result_summary)
        .where(
            BackgroundTask.table_id == table_id,
            BackgroundTask.task_type == FIND_UNUSED,
            BackgroundTask.status == TaskStatus.COMPLETED,
        )
        .order_by(BackgroundTask.id.desc())
        .limit(1)
    )
    # Another table can have this place since.
    if summary is None or summary["table_uuid"] != library.uuid_of(table):
        return None
    return UnusedFiles.model_validate(summary)


async def _reopen(table: Table, source: dict[str, Any]) -> Table:
    """Open the table again, after its folder was listed.

    Otherwise a file that was there before, and was added to the table meanwhile, looks unused.
    """
    again = (await open_table(read_source(source))).table
    if not isinstance(again, Table) or again.location() != table.location():
        raise find.NotCertainError("The table changed too much while its files were listed")
    return again


async def _used_by(
    name: str, table: Table, folder: find.Folder, reporter: inspection.Reporter
) -> set[str]:
    """Return every file that any snapshot, statistics or newer metadata file names."""
    unnamed = await asyncio.to_thread(find.other_metadata, table, folder)
    others = await inspection.read_all(
        name,
        reporter,
        unnamed,
        lambda path: find.read_metadata(table, path),
        "Reading metadata files",
    )
    snapshots, statistics = find.other_snapshots(table, others, folder)
    own = table.metadata.snapshots
    lists = await inspection.read_all(
        name,
        reporter,
        [*own, *snapshots],
        lambda each: each.manifests(table.io),
        "Reading versions",
    )
    manifests = {
        each.manifest_path: each
        for position, found in enumerate(lists)
        for each in found
        # A failed write can have left a part of its files.
        if position < len(own) or find.is_there(folder, each.manifest_path)
    }
    files = await inspection.read_all(
        name,
        reporter,
        list(manifests.values()),
        lambda each: [file.file_path for file in inspection.live_files(table, each)],
        "Reading which files are used",
    )
    return {
        *(each.manifest_list for each in [*own, *snapshots]),
        *manifests,
        *(path for each in files for path in each),
        *find.statistics_of(table.metadata),
        *statistics,
    }


async def find_unused(
    sessions: Sessions, task_id: int, reporter: inspection.Reporter
) -> dict[str, Any]:
    """Find the unused files of the table that a task names.

    Raises:
        ConnectionFailedError: The table can't be reached, or not everything could be read.
        NotFoundError: The table is gone, or not an Iceberg table that can be read.
        NotCertainError: It can't be told which files are unused.
    """
    entry, opened, _ = await inspection.open_snapshots(sessions, task_id, reporter)
    if not isinstance(opened, Table):
        raise NotFoundError("Only Iceberg tables are looked at here")
    find.check_allowed(opened)
    await reporter.progress(0, 0, "Listing the table's folder")
    folder = await call(entry.name, lambda: find.list_folder(opened), LIST_SECONDS)
    await reporter.log(f"Files in the folder: {len(folder.files):,}")
    table = await _reopen(opened, entry.source)
    used = await _used_by(entry.name, table, folder, reporter)
    now = datetime.now(UTC)
    await reporter.progress(0, 0, "Comparing")
    partitions = {field.name for spec in table.specs().values() for field in spec.fields}
    found = await asyncio.to_thread(find.compare, folder, used, partitions, now)
    return UnusedFiles(
        table_uuid=library.uuid_of(entry),
        checked_at=now,
        listed=len(folder.files),
        files=len(found.unused),
        bytes=sum(each.bytes for each in found.unused),
        recent=found.recent,
        elsewhere=found.elsewhere,
        largest=[
            UnusedFile(
                path=each.path.removeprefix(folder.location + "/"),
                bytes=each.bytes,
                written_at=each.written_at,
            )
            for each in found.unused[:FILES_SHOWN]
        ],
        command=commands_for(read_source(entry.source), "iceberg").unused_files,
    ).model_dump(mode="json")
