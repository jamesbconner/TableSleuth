"""Inspects one table, from opening it to keeping what was found."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from typing import Any, Final, Protocol

from pyiceberg.table import Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, Inspection, TrackedTable
from tablesleuth.schemas.connections import CatalogKind, MaintenanceStatus
from tablesleuth.schemas.tables import CatalogSource, PathSource, read_source
from tablesleuth.schemas.task import LogLevel
from tablesleuth.services import findings, library, tasks
from tablesleuth.services.connections import (
    ConnectionFailedError,
    NotFoundError,
    get_maintenance,
)
from tablesleuth.services.connections.catalogs import properties_of
from tablesleuth.services.connections.run import call
from tablesleuth.services.inspection import delta, iceberg, store
from tablesleuth.services.inspection.column_searches import ColumnSearches
from tablesleuth.services.inspection.delta_upkeep import OldFiles, find_old_files, read_layout
from tablesleuth.services.inspection.facts import Details, History, Upkeep, pack
from tablesleuth.services.inspection.file_lists import read_list
from tablesleuth.services.inspection.iceberg_upkeep import OldFileSearch
from tablesleuth.services.tables import OpenDelta, OpenTable, commits_since_checkpoint, open_table

INSPECT: Final = "inspect"
READ_OLDER: Final = "read_older_versions"
LIST_FILES: Final = "list_files"
READS_AT_ONCE: Final = 6
# Each takes about a quarter of a second on S3.
VERSIONS_AT_ONCE: Final = 100

Sessions = async_sessionmaker[AsyncSession]


class Reporter(Protocol):
    """Tells the user how far it is."""

    async def progress(self, current: int, total: int, message: str) -> None:
        """Report progress."""

    async def log(self, message: str, level: LogLevel = "info") -> None:
        """Add a line to the log."""


@dataclass(frozen=True)
class _Run:
    """What every step needs."""

    sessions: Sessions
    entry: TrackedTable
    reporter: Reporter


@dataclass(frozen=True)
class _Outcome:
    current: str | None
    new: int
    # What could not be read, in words for the user.
    missing: list[str]
    # What the rules said, if they could run.
    verdict: findings.Verdict | None = None


async def start(
    session: AsyncSession, table_id: int, task_type: str = INSPECT, **arguments: str
) -> BackgroundTask:
    """Queue one of this module's tasks, or return the same one if it is active.

    Raises:
        NotFoundError: The table is not in the library.
        QueueUnavailableError: It could not be queued.
    """
    await library.get_table(session, table_id)
    return await tasks.enqueue(session, task_type, table_id, arguments)


async def read_all[T, R](
    name: str, reporter: Reporter, items: Sequence[T], read: Callable[[T], R], message: str
) -> list[R]:
    """Read several things at the same time, and return the results in the same order.

    Args:
        name: The table, for the log.
        reporter: Told how many are done.
        items: What to read.
        read: Reads one, and may block.
        message: What is going on.

    Raises:
        ConnectionFailedError: One of them could not be read.
    """
    limit, done = asyncio.Semaphore(READS_AT_ONCE), 0

    async def one(item: T) -> R:
        nonlocal done
        async with limit:
            result = await call(name, lambda: read(item))
        done += 1
        await reporter.progress(done, len(items), message)
        return result

    # Unlike gather, a group stops the others when one fails.
    try:
        async with asyncio.TaskGroup() as group:
            reading = [group.create_task(one(item)) for item in items]
    except* ConnectionFailedError as errors:
        raise ConnectionFailedError(str(errors.exceptions[0])) from None
    return [each.result() for each in reading]


async def _open(
    sessions: Sessions, task_id: int, reporter: Reporter
) -> tuple[TrackedTable, OpenTable]:
    """Open the table that a task is about, and keep the result of checking it."""
    async with sessions() as session:
        table_id = (await tasks.get_task(session, task_id)).table_id
    if table_id is None:
        raise NotFoundError("This task has no table")
    return await _open_table(sessions, table_id, reporter)


async def _open_table(
    sessions: Sessions, table_id: int, reporter: Reporter
) -> tuple[TrackedTable, OpenTable]:
    await reporter.progress(0, 0, "Opening the table")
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


async def _keep_history(run: _Run, history: History) -> int:
    async with run.sessions() as session:
        new = await store.save_history(session, run.entry, history)
    await run.reporter.log(f"New snapshots: {new:,} of {len(history.present):,}")
    return new


async def _keep_details(run: _Run, details: Details | None) -> None:
    async with run.sessions() as session:
        await store.save_details(session, run.entry, details)


async def _read_files(
    run: _Run, table: Table | OpenDelta, snapshot_id: str
) -> tuple[int, bytes, ColumnSearches]:
    if isinstance(table, OpenDelta):
        await run.reporter.progress(0, 0, "Listing files")
        files, find = await call(run.entry.name, lambda: delta.read_files(table, int(snapshot_id)))
        # Not as a part of the call, which has to be over within seconds.
        searches = await asyncio.to_thread(find)
    else:
        manifests = await call(run.entry.name, lambda: iceberg.list_manifests(table, snapshot_id))
        columns = iceberg.choose_columns(table, snapshot_id, manifests)
        lists = await read_all(
            run.entry.name,
            run.reporter,
            manifests,
            lambda each: iceberg.read_manifest(table, each, columns),
            "Listing files",
        )
        files = [file for rows, _ in lists for file in rows]
        searches = await asyncio.to_thread(
            iceberg.find_column_searches, [found for _, found in lists], columns
        )
    return *await asyncio.to_thread(pack, files), searches


async def _keep_files(run: _Run, table: Table | OpenDelta, snapshot_id: str) -> None:
    """Keep the file list of a snapshot, unless it is known."""
    async with run.sessions() as session:
        row = await store.snapshot_without_files(session, run.entry, snapshot_id)
    if row is None:
        await run.reporter.log("The files of this snapshot are known already")
        return
    files, data, searches = await _read_files(run, table, snapshot_id)
    async with run.sessions() as session:
        await store.save_files(session, run.entry, row, files, data, searches)
    await run.reporter.log(f"Listed {files:,} files")


async def _keep_current_files(run: _Run, table: Table | OpenDelta, snapshot_id: str) -> list[str]:
    """Keep the current file list. Returns what could not be read."""
    try:
        await _keep_files(run, table, snapshot_id)
    except ConnectionFailedError as exc:
        return [f"The list of files: {exc}"]
    return []


async def _keep_versions(run: _Run, table: OpenDelta, versions: Sequence[int]) -> int:
    """Keep the totals of Delta versions. Each is saved at once, so that stopping loses little."""
    reader = delta.VersionReader(table)
    for done, version in enumerate(versions, 1):
        facts = await call(run.entry.name, partial(reader.read, version))
        async with run.sessions() as session:
            await store.save_version(session, run.entry, version, facts)
        await run.reporter.progress(done, len(versions), "Reading versions")
    if versions:
        await run.reporter.log(f"Read the totals of {len(versions):,} versions")
    return len(versions)


async def _delta_history(run: _Run, table: OpenDelta) -> History:
    async with run.sessions() as session:
        known = await store.known_snapshots(session, run.entry)
    commits = sorted(table.log.commits)
    new = [version for version in commits if str(version) not in known]
    readable = {str(version) for version in table.log.readable}
    return History(
        snapshots=await read_all(
            run.entry.name,
            run.reporter,
            new,
            lambda version: delta.read_version(table, version),
            "Reading the log",
        ),
        schemas=[],
        current=str(table.table.version()),
        present=[str(version) for version in commits],
        # Also those that were stored before the table cleaned up its log.
        unavailable=sorted(known - readable),
    )


def _catalog_kind(source: CatalogSource | PathSource) -> CatalogKind | None:
    return properties_of(source.catalog)[0] if isinstance(source, CatalogSource) else None


async def _ask_aws(source: CatalogSource | PathSource) -> tuple[MaintenanceStatus | None, str]:
    """Return how AWS's maintenance goes, or why that is not known."""
    if not isinstance(source, CatalogSource):
        return None, ""
    try:
        return await get_maintenance(source.catalog, source.namespace, source.table), ""
    except (ConnectionFailedError, NotFoundError) as exc:
        return None, str(exc)


async def _known[T](run: _Run, read: Callable[[], T]) -> T | str:
    """Return a fact that only one rule needs, or why it is not known."""
    try:
        return await call(run.entry.name, read)
    except ConnectionFailedError as exc:
        return str(exc)


def _upkeep(table: OpenDelta, old: OldFiles | str) -> Upkeep:
    commits = len(commits_since_checkpoint(table.log))
    if isinstance(old, str):
        return Upkeep(commits, problem=old)
    return Upkeep(commits, old.all.files, old.all.bytes, old.expired.files, old.expired.bytes)


async def _search_old_files(run: _Run, search: OldFileSearch) -> None:
    """Read the manifests of every snapshot, unless there are too many."""
    message = "Looking for files of old snapshots"
    if search.too_many():
        return
    await read_all(run.entry.name, run.reporter, search.snapshots, search.list, message)
    manifests = list(search.manifests.values())
    if not search.too_many():
        await read_all(run.entry.name, run.reporter, manifests, search.read, message)


async def _iceberg_upkeep(run: _Run, table: Table, facts: findings.TableFacts) -> Upkeep:
    if len(table.snapshots()) < 2:
        return Upkeep(old_files=0, old_bytes=0, expired_files=0, expired_bytes=0)
    expired, problem = findings.find_expired(facts)
    current = facts.iceberg.current if facts.iceberg else None
    search = OldFileSearch(table, current, {each.snapshot_id for each in expired or []})
    try:
        await _search_old_files(run, search)
    except ConnectionFailedError as exc:
        return Upkeep(problem=str(exc))
    if much := search.too_many():
        return Upkeep(problem=f"The table has too many {much} to look at all in an inspection")
    old, free = search.old(), search.expired()
    upkeep = Upkeep(old_files=old.files, old_bytes=old.bytes, problem=problem)
    if expired is None:
        return upkeep
    return replace(upkeep, expired_files=free.files, expired_bytes=free.bytes)


async def _delta_facts(run: _Run, table: OpenDelta, details: Details) -> findings.DeltaFacts:
    async with run.sessions() as session:
        versions = await store.snapshots_in_table(session, run.entry)
    await run.reporter.progress(0, 0, "Looking for files of old versions")
    old = await _known(run, lambda: find_old_files(table))
    upkeep = _upkeep(table, old)
    await _keep_details(run, replace(details, upkeep=upkeep))
    return findings.DeltaFacts(
        commits_since_checkpoint=len(commits_since_checkpoint(table.log)),
        unused=old if isinstance(old, str) else old.expired,
        layout=await _known(run, lambda: read_layout(table, versions)),
        changes=versions,
    )


def _iceberg_facts(details: Details, history: History) -> findings.IcebergFacts:
    return findings.IcebergFacts(
        now=datetime.now(UTC),
        current=history.current,
        snapshots=history.snapshots,
        refs=details.refs,
        statistics=details.statistics or [],
    )


async def _facts(
    run: _Run, details: Details, own: findings.IcebergFacts | findings.DeltaFacts
) -> findings.TableFacts:
    """Return what the rules need to know, other than the files."""
    source = read_source(run.entry.source)
    table_format = run.entry.report["format"]
    kind = _catalog_kind(source)
    in_s3_tables = kind == "s3tables"
    status, error = await _ask_aws(source) if in_s3_tables else (None, "")
    return findings.TableFacts(
        format=table_format,
        files=None,
        partitioned=bool(details.partitioned_by),
        properties=details.properties,
        iceberg=own if isinstance(own, findings.IcebergFacts) else None,
        delta=own if isinstance(own, findings.DeltaFacts) else None,
        in_s3_tables=in_s3_tables,
        maintenance=status,
        maintenance_error=error,
        commands=findings.commands_for(source, table_format),
        athena=findings.athena_commands(
            source,
            run.entry.report["format_version"] if table_format == "iceberg" else None,
            in_glue=kind == "glue",
        ),
    )


async def _judge(run: _Run, facts: findings.TableFacts, current: str | None) -> findings.Verdict:
    """Look for problems in the current version."""
    await run.reporter.progress(0, 0, "Looking for problems")
    data = searches = None
    if current is None:
        # Nothing was ever written, which is known for certain.
        data, searches = pack([])[1], ColumnSearches(0, 0, [])
    else:
        async with run.sessions() as session:
            snapshot = await store.get_snapshot(session, run.entry.id, current)
            data = await store.get_files(session, snapshot)
            stored = await store.get_searches(session, snapshot)
            searches = None if stored is None else ColumnSearches.of(stored)
    async with run.sessions() as session:
        limits = await findings.load_limits(session)

    def work() -> findings.Verdict:
        files = None if data is None else read_list(data)
        return findings.judge(replace(facts, files=files, searches=searches), limits)

    verdict = await asyncio.to_thread(work)
    await run.reporter.log(f"Problems found: {len(verdict.problems)}")
    return verdict


async def _inspect_delta(run: _Run, table: OpenDelta) -> _Outcome:
    history = await _delta_history(run, table)
    new = await _keep_history(run, history)
    details = await asyncio.to_thread(delta.read_details, table.table)
    await _keep_details(run, details)
    missing = []
    async with run.sessions() as session:
        unread = await store.without_totals(session, run.entry)
    newest = table.table.version() - VERSIONS_AT_ONCE
    try:
        await _keep_versions(run, table, [version for version in unread if version > newest])
    except ConnectionFailedError as exc:
        missing.append(f"The totals of some versions: {exc}")
    current = str(table.table.version())
    missing += await _keep_current_files(run, table, current)
    facts = await _facts(run, details, await _delta_facts(run, table, details))
    return _Outcome(current, new, missing, await _judge(run, facts, current))


async def _inspect_iceberg(run: _Run, table: Table) -> _Outcome:
    history = await asyncio.to_thread(iceberg.read_history, table)
    new = await _keep_history(run, history)
    details = iceberg.read_details(table)
    await _keep_details(run, details)
    missing = []
    if history.current is not None:
        missing = await _keep_current_files(run, table, history.current)
    own = _iceberg_facts(details, history)
    facts = await _facts(run, details, own)
    upkeep = await _iceberg_upkeep(run, table, facts)
    await _keep_details(run, replace(details, upkeep=upkeep))
    if upkeep.expired_files is not None and upkeep.expired_bytes is not None:
        unused = findings.Unused(upkeep.expired_files, upkeep.expired_bytes)
        own = replace(own, unused=unused)
    if (current := history.current) is not None:
        sizes = await _known(run, lambda: iceberg.manifest_sizes(table, current))
        own = replace(own, manifests=sizes)
    facts = replace(facts, iceberg=own)
    return _Outcome(history.current, new, missing, await _judge(run, facts, history.current))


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
    entry, opened = await _open(sessions, task_id, reporter)
    run = _Run(sessions, entry, reporter)
    if opened.table is None:
        await _keep_details(run, None)
        outcome = _Outcome(None, 0, opened.report.problems)
        result = "unreadable"
    else:
        if isinstance(opened.table, OpenDelta):
            outcome = await _inspect_delta(run, opened.table)
        else:
            outcome = await _inspect_iceberg(run, opened.table)
        result = "partial" if outcome.missing else "complete"

    for problem in outcome.missing:
        await reporter.log(problem, "warning")
    verdict = outcome.verdict
    async with sessions() as session:
        if verdict is not None:
            await findings.save_verdict(session, entry, verdict, complete=result == "complete")
        session.add(
            Inspection(
                table_id=entry.id,
                task_id=task_id,
                result=result,
                missing=outcome.missing,
                unchecked=None if verdict is None else verdict.unchecked_titles(),
                snapshot_id=outcome.current,
                new_snapshots=outcome.new,
                started_at=started,
                finished_at=datetime.now(UTC),
            )
        )
        await session.commit()
    return {"result": result, "new_snapshots": outcome.new}


async def read_older(sessions: Sessions, task_id: int, reporter: Reporter) -> dict[str, Any]:
    """Read the totals of the next Delta versions that have none yet, newest first.

    Raises:
        ConnectionFailedError: The table can't be reached.
        NotFoundError: The table is gone, or not a Delta table that can be read.
    """
    entry, opened = await _open(sessions, task_id, reporter)
    if not isinstance(opened.table, OpenDelta):
        raise NotFoundError("Only Delta tables that can be read have versions to read")
    readable = opened.table.log.readable
    async with sessions() as session:
        unread = await store.without_totals(session, entry)
    # The log can have been cleaned up since the last inspection.
    versions = [version for version in unread if version in readable][-VERSIONS_AT_ONCE:]
    run = _Run(sessions, entry, reporter)
    return {"versions": await _keep_versions(run, opened.table, versions)}


async def open_snapshots(
    sessions: Sessions, task_id: int, reporter: Reporter, *names: str
) -> tuple[TrackedTable, Table | OpenDelta, list[str]]:
    """Open the table that a task is about, and return it with snapshots that the task names.

    Args:
        sessions: Opens database sessions.
        task_id: The task.
        reporter: Told what is going on.
        names: The task's arguments that hold the ids.

    Raises:
        ConnectionFailedError: The table can't be reached.
        NotFoundError: The table is gone, can't be read, or no longer has this snapshot.
    """
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
    if task.table_id is None:
        raise NotFoundError("This task has no table")
    ids = [task.arguments[name] for name in names]
    return *await open_versions(sessions, task.table_id, ids, reporter), ids


async def open_versions(
    sessions: Sessions, table_id: int, snapshot_ids: Sequence[str], reporter: Reporter
) -> tuple[TrackedTable, Table | OpenDelta]:
    """Open a table in the library, and make sure that it is the one with these snapshots.

    Raises:
        ConnectionFailedError: The table can't be reached.
        NotFoundError: The table is gone, can't be read, or no longer has these snapshots.
    """
    entry, opened = await _open_table(sessions, table_id, reporter)
    if opened.table is None:
        raise NotFoundError(". ".join(opened.report.problems))
    async with sessions() as session:
        known = await store.known_snapshots(session, entry)
    if any(each not in known for each in snapshot_ids):
        raise NotFoundError("Another table has this place now, so this snapshot is gone")
    return entry, opened.table


async def open_snapshot(
    sessions: Sessions, task_id: int, reporter: Reporter
) -> tuple[TrackedTable, Table | OpenDelta, str]:
    """Do the same for a task about one snapshot. See ``open_snapshots``."""
    entry, table, [snapshot_id] = await open_snapshots(sessions, task_id, reporter, "snapshot_id")
    return entry, table, snapshot_id


async def list_files(sessions: Sessions, task_id: int, reporter: Reporter) -> dict[str, Any]:
    """Keep the file list of the snapshot that a task names.

    Raises:
        ConnectionFailedError: The table can't be reached.
        NotFoundError: The table is gone, can't be read, or no longer has this snapshot.
    """
    entry, table, snapshot_id = await open_snapshot(sessions, task_id, reporter)
    await _keep_files(_Run(sessions, entry, reporter), table, snapshot_id)
    return {"snapshot_id": snapshot_id}
