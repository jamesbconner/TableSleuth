"""Keeps the user's list of tables."""

import hashlib
import json
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import BackgroundTask, TrackedTable
from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.tables import (
    CatalogSource,
    PathSource,
    TableBelow,
    TableReport,
    TablesBelow,
    read_source,
)
from tablesleuth.services import tables, task_updates
from tablesleuth.services.connections import (
    ConnectionFailedError,
    NotFoundError,
    get_maintenance,
)
from tablesleuth.services.storage import LocationError, rules

NAME_LENGTH = 200


class AlreadyAddedError(Exception):
    """The table is in the library already. The message is safe to show."""


class DifferentTableError(Exception):
    """The catalog has another table under the same name. The message is safe to show."""


def _key(source: CatalogSource | PathSource) -> str:
    """Return the same text for every way to write the same source."""
    if isinstance(source, CatalogSource):
        parts = [source.catalog, *source.namespace, source.table]
    else:
        parts = [rules().resolve(source.path).rstrip("/")]
    return hashlib.sha256(json.dumps([source.kind, *parts]).encode()).hexdigest()


def uuid_of(table: TrackedTable) -> str:
    """Return the id of the table that is now behind this entry."""
    return table.report.get("table_id") or ""


def _default_name(source: CatalogSource | PathSource) -> str:
    if isinstance(source, CatalogSource):
        name = ".".join([*source.namespace, source.table])
    else:
        folders = source.path.replace("\\", "/").rstrip("/").split("/")
        # A metadata file is in <table>/metadata.
        is_file = source.path.endswith(".metadata.json") and len(folders) > 2
        name = folders[-3 if is_file else -1]
    return name[:NAME_LENGTH]


async def list_tables(session: AsyncSession) -> Sequence[TrackedTable]:
    """Return every table in the library, by name."""
    found = await session.scalars(
        select(TrackedTable).order_by(func.lower(TrackedTable.name), TrackedTable.id)
    )
    return found.all()


async def get_table(session: AsyncSession, table_id: int) -> TrackedTable:
    """Return one table.

    Raises:
        NotFoundError: It is not in the library.
    """
    table = await session.get(TrackedTable, table_id, populate_existing=True)
    if table is None:
        raise NotFoundError("There is no such table in the library")
    return table


async def _refuse_second(session: AsyncSession, key: str) -> None:
    """Raise AlreadyAddedError when a table with this source is in the library."""
    taken = await session.scalar(select(TrackedTable.name).where(TrackedTable.source_key == key))
    # Gives the database connection back for the check that follows, which can take long.
    await session.rollback()
    if taken is not None:
        raise AlreadyAddedError(f"This table is in the library already, as {taken}")


async def add_table(session: AsyncSession, source: CatalogSource | PathSource) -> TrackedTable:
    """Check a table and add it to the library, also when it turns out to be unreadable.

    Raises:
        AlreadyAddedError: It is in the library already.
        ConnectionFailedError: It can't be reached, or its path is not allowed.
        NotFoundError: There is no table.
    """
    try:
        key = _key(source)
    except LocationError as exc:
        raise ConnectionFailedError(str(exc)) from None
    await _refuse_second(session, key)
    report = await tables.check_table(source)
    added = await session.scalar(
        insert(TrackedTable)
        .values(
            name=_default_name(source),
            source=source.model_dump(),
            source_key=key,
            report=report.model_dump(),
            reported_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=[TrackedTable.source_key])
        .returning(TrackedTable.id)
    )
    await session.commit()
    if added is None:
        raise AlreadyAddedError("This table was just added")
    return await get_table(session, added)


def _places(table: TrackedTable) -> set[str]:
    """Return where a table is, as far as that is known."""
    source = read_source(table.source)
    known = [table.report.get("location"), source.path if isinstance(source, PathSource) else None]
    found = set()
    for location in filter(None, known):
        # The location can be on another computer, and then no folder here is that table.
        with suppress(LocationError):
            found.add(rules().resolve(location).rstrip("/"))
    return found


async def find_tables(session: AsyncSession, path: str) -> TablesBelow:
    """Find the tables in a folder and in all folders in it, and those that the library has.

    Raises:
        ConnectionFailedError: It can't be read, or may not be.
        NotFoundError: There is no folder.
    """
    found = await tables.find_tables(path)
    known = {place: each.id for each in await list_tables(session) for place in _places(each)}
    return TablesBelow(
        path=path,
        complete=found.complete,
        tables=[
            TableBelow(
                name=each.name,
                path=f"{path.rstrip('/')}/{each.name}".rstrip("/"),
                format=each.format,
                library_id=known.get(each.place),
            )
            for each in found.tables
        ],
    )


def _was_recreated(old: dict[str, Any], new: TableReport) -> bool:
    # An unreadable table has no id to compare.
    before = old.get("table_id")
    return bool(before and new.table_id and before != new.table_id)


async def save_check(
    session: AsyncSession, table_id: int, outcome: TableReport | str
) -> TrackedTable:
    """Keep what a check found, or why it could not open the table.

    Raises:
        NotFoundError: The table was removed from the library in the meantime.
    """
    table = await get_table(session, table_id)
    if isinstance(outcome, str):
        table.check_error = outcome
    else:
        report = outcome
        table.check_error = None
        now = datetime.now(UTC)
        if _was_recreated(table.report, report):
            table.recreated_at = now
        # Keeps the id, so that a table that can't be read for a while is still recognized.
        report.table_id = report.table_id or table.report.get("table_id")
        table.report = report.model_dump()
        table.reported_at = now
    await session.commit()
    return table


def _is_same(known: dict[str, Any], found: TableReport) -> bool:
    """Tell whether a check found the table that was known before."""
    before = known.get("table_id")
    if before and found.table_id:
        return bool(before == found.table_id)
    # Old Iceberg tables can be without an id.
    place = (known.get("location") or "").rstrip("/")
    return bool(place) and place == (found.location or "").rstrip("/")


async def move_table(session: AsyncSession, table_id: int, catalog: str) -> TrackedTable:
    """Read a table from another catalog from now on, and keep everything known about it.

    This is for a catalog that got another name in the user's file. The table itself is not touched.

    Raises:
        AlreadyAddedError: The table of the other catalog is in the library already.
        ConnectionFailedError: The other catalog can't be reached.
        DifferentTableError: The other catalog has another table under the same name.
        NotFoundError: There is no such table or catalog, or the table is not from a catalog.
    """
    table = await get_table(session, table_id)
    source, known = read_source(table.source), table.report
    if not isinstance(source, CatalogSource):
        raise NotFoundError("This table is not from a catalog")
    moved = source.model_copy(update={"catalog": catalog})
    key = _key(moved)
    await _refuse_second(session, key)

    report = await tables.check_table(moved)
    if not _is_same(known, report):
        raise DifferentTableError(f"{catalog} has another table under this name")
    table = await get_table(session, table_id)
    table.source, table.source_key = moved.model_dump(), key
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AlreadyAddedError("This table was just added") from None
    return await save_check(session, table_id, report)


async def maintenance(session: AsyncSession, table_id: int) -> MaintenanceStatus:
    """Return how AWS's maintenance of a table in S3 Tables is going.

    Raises:
        ConnectionFailedError: AWS can't be reached or refuses.
        NotFoundError: The table is not in the library or not in S3 Tables.
    """
    source = read_source((await get_table(session, table_id)).source)
    await session.rollback()
    if not isinstance(source, CatalogSource):
        raise NotFoundError("This table is not in S3 Tables")
    return await get_maintenance(source.catalog, source.namespace, source.table)


async def rename_table(session: AsyncSession, table_id: int, name: str) -> TrackedTable:
    """Change the name a table has in the library.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await get_table(session, table_id)
    table.name = name
    await session.commit()
    return table


async def remove_table(session: AsyncSession, table_id: int) -> None:
    """Take a table out of the library. The table itself is not touched.

    Raises:
        NotFoundError: The table is not in the library.
    """
    # The database deletes the table's tasks with it, and a worker notices that and stops.
    query = select(BackgroundTask.id).where(BackgroundTask.table_id == table_id)
    task_ids = (await session.scalars(query)).all()
    removed = await session.scalar(
        delete(TrackedTable).where(TrackedTable.id == table_id).returning(TrackedTable.id)
    )
    await session.commit()
    if removed is None:
        raise NotFoundError("There is no such table in the library")
    for task_id in task_ids:
        await task_updates.publish(task_id)
