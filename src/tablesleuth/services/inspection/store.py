"""Keeps what inspections find in PostgreSQL."""

from collections.abc import Sequence
from dataclasses import asdict
from typing import Final

from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import FileList, Inspection, SchemaVersion, Snapshot, TrackedTable
from tablesleuth.services import library
from tablesleuth.services.inspection.facts import History

LISTS_KEPT: Final = 10


def uuid_of(table: TrackedTable) -> str:
    """Return the id of the table that is now behind this entry in the library."""
    return table.report.get("table_id") or ""


def _of(table: TrackedTable) -> tuple[ColumnElement[bool], ...]:
    return (Snapshot.table_id == table.id, Snapshot.table_uuid == uuid_of(table))


async def save_history(session: AsyncSession, table: TrackedTable, history: History) -> int:
    """Add the snapshots and schemas that are new, and mark the snapshots that are gone.

    Returns:
        The number of new snapshots.
    """
    owner = {"table_id": table.id, "table_uuid": uuid_of(table)}
    known = set(await session.scalars(select(Snapshot.snapshot_id).where(*_of(table))))
    new = [each for each in history.snapshots if each.snapshot_id not in known]
    if new:
        rows = [{**owner, **asdict(each), "in_table": True, "is_current": False} for each in new]
        await session.execute(insert(Snapshot).on_conflict_do_nothing(), rows)
    if history.schemas:
        schemas = [{**owner, **asdict(each)} for each in history.schemas]
        await session.execute(insert(SchemaVersion).on_conflict_do_nothing(), schemas)

    present = [each.snapshot_id for each in history.snapshots]
    in_table = Snapshot.snapshot_id == func.any(present)
    is_current = Snapshot.snapshot_id.is_not_distinct_from(history.current)
    await session.execute(
        update(Snapshot)
        .where(
            *_of(table),
            (Snapshot.in_table != in_table) | (Snapshot.is_current != is_current),
        )
        .values(in_table=in_table, is_current=is_current)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return len(new)


async def snapshot_without_files(
    session: AsyncSession, table: TrackedTable, snapshot_id: str
) -> int | None:
    """Return the database id of a snapshot, or None if its files are stored already."""
    return await session.scalar(
        select(Snapshot.id)
        .outerjoin(FileList)
        .where(*_of(table), Snapshot.snapshot_id == snapshot_id, FileList.files.is_(None))
    )


async def save_files(
    session: AsyncSession, table: TrackedTable, snapshot_row: int, files: int, data: bytes
) -> None:
    """Keep the file list of a snapshot, and drop the table's oldest lists."""
    await session.execute(
        insert(FileList)
        .values(snapshot_row=snapshot_row, files=files, data=data)
        .on_conflict_do_nothing()
    )
    of_table = (
        select(FileList.snapshot_row).join(Snapshot).where(Snapshot.table_id == table.id).subquery()
    )
    newest = (
        select(FileList.snapshot_row)
        .join(Snapshot)
        .where(Snapshot.table_id == table.id)
        .order_by(FileList.created_at.desc(), FileList.snapshot_row.desc())
        .limit(LISTS_KEPT)
    )
    await session.execute(
        delete(FileList)
        .where(
            FileList.snapshot_row.in_(select(of_table)),
            FileList.snapshot_row.not_in(newest),
        )
        .execution_options(synchronize_session=False)
    )
    await session.commit()


async def list_inspections(
    session: AsyncSession, table_id: int, limit: int
) -> Sequence[Inspection]:
    """Return a table's newest inspections first.

    Raises:
        NotFoundError: The table is not in the library.
    """
    await library.get_table(session, table_id)
    found = await session.scalars(
        select(Inspection)
        .where(Inspection.table_id == table_id)
        .order_by(Inspection.id.desc())
        .limit(limit)
    )
    return found.all()


async def list_snapshots(
    session: AsyncSession, table_id: int, limit: int, offset: int
) -> tuple[int, Sequence[Snapshot]]:
    """Return how many snapshots are known, and some of them, newest first.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    total = await session.scalar(select(func.count()).select_from(Snapshot).where(*_of(table)))
    found = await session.scalars(
        select(Snapshot)
        .where(*_of(table))
        .order_by(Snapshot.committed_at.desc(), Snapshot.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return total or 0, found.all()
