"""Keeps the user's list of tables."""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import BackgroundTask, TrackedTable
from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.tables import CatalogSource, PathSource, TableReport, read_source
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


def _key(source: CatalogSource | PathSource) -> str:
    """Return the same text for every way to write the same source."""
    if isinstance(source, CatalogSource):
        parts = [source.catalog, *source.namespace, source.table]
    else:
        parts = [rules().resolve(source.path).rstrip("/")]
    return hashlib.sha256(json.dumps([source.kind, *parts]).encode()).hexdigest()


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
    taken = await session.scalar(select(TrackedTable.name).where(TrackedTable.source_key == key))
    # Gives the database connection back while the check runs.
    await session.rollback()
    if taken is not None:
        raise AlreadyAddedError(f"This table is in the library already, as {taken}")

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


def _was_recreated(old: dict[str, Any], new: TableReport) -> bool:
    # An unreadable table has no id to compare.
    before = old.get("table_id")
    return bool(before and new.table_id and before != new.table_id)


async def check_again(session: AsyncSession, table_id: int) -> TrackedTable:
    """Check a table and keep the result. A check that can't open it keeps the earlier report.

    Raises:
        NotFoundError: The table is not in the library.
    """
    source = read_source((await get_table(session, table_id)).source)
    await session.rollback()
    try:
        report = await tables.check_table(source)
    except (ConnectionFailedError, NotFoundError) as exc:
        return await save_check(session, table_id, str(exc))
    return await save_check(session, table_id, report)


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
