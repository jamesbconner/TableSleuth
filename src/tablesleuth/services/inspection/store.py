"""Keeps what inspections find in PostgreSQL."""

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any, Final

from sqlalchemy import ColumnElement, Row, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from tablesleuth.db import FileList, Inspection, SchemaVersion, Snapshot, TrackedTable
from tablesleuth.services import library
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.inspection.column_searches import ColumnSearches
from tablesleuth.services.inspection.facts import Details, History, SnapshotFacts, VersionFacts
from tablesleuth.services.inspection.schemas import (
    Change,
    Column,
    Step,
    Version,
    compare,
    list_columns,
    trace,
)

LISTS_KEPT: Final = 10
# More than a chart can show, and still quick to send.
TREND_LIMIT: Final = 2000


def _columns(facts: SnapshotFacts) -> dict[str, Any]:
    columns = {**asdict(facts), **asdict(facts.numbers)}
    del columns["numbers"]
    return columns


def _of(table: TrackedTable) -> tuple[ColumnElement[bool], ...]:
    return (Snapshot.table_id == table.id, Snapshot.table_uuid == library.uuid_of(table))


async def known_snapshots(session: AsyncSession, table: TrackedTable) -> set[str]:
    """Return the ids of the snapshots that are stored."""
    return set(await session.scalars(select(Snapshot.snapshot_id).where(*_of(table))))


async def snapshots_in_table(session: AsyncSession, table: TrackedTable) -> Sequence[Snapshot]:
    """Return the snapshots that the table still has, in no order."""
    found = await session.scalars(select(Snapshot).where(*_of(table), Snapshot.in_table))
    return found.all()


async def save_history(session: AsyncSession, table: TrackedTable, history: History) -> int:
    """Add the snapshots and schemas that are new, and mark the snapshots that are gone.

    Returns:
        The number of new snapshots.
    """
    owner = {"table_id": table.id, "table_uuid": library.uuid_of(table)}
    known = await known_snapshots(session, table)
    new = [each for each in history.snapshots if each.snapshot_id not in known]
    if new:
        seen = {"in_table": True, "is_current": False}
        rows = [{**owner, **seen, **_columns(each)} for each in new]
        await session.execute(insert(Snapshot).on_conflict_do_nothing(), rows)
    if history.schemas:
        schemas = [{**owner, **asdict(each)} for each in history.schemas]
        await session.execute(insert(SchemaVersion).on_conflict_do_nothing(), schemas)

    in_table = Snapshot.snapshot_id == func.any(history.present)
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
    if history.unavailable:
        await session.execute(
            update(Snapshot)
            .where(
                *_of(table),
                Snapshot.totals == "not_read",
                Snapshot.snapshot_id == func.any(history.unavailable),
            )
            .values(totals="unavailable")
            .execution_options(synchronize_session=False)
        )
    await session.commit()
    return len(new)


async def save_details(session: AsyncSession, table: TrackedTable, details: Details | None) -> None:
    """Keep what a table says about itself now, or forget it when that can't be read."""
    await session.execute(
        update(TrackedTable)
        .where(TrackedTable.id == table.id)
        .values(details=asdict(details) if details else None)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


async def without_totals(session: AsyncSession, table: TrackedTable) -> list[int]:
    """Return the Delta versions whose totals can still be read, oldest first."""
    found = await session.scalars(
        select(Snapshot.snapshot_id).where(*_of(table), Snapshot.totals == "not_read")
    )
    return sorted(int(each) for each in found)


async def _schema_id(
    session: AsyncSession, table: TrackedTable, fields: list[dict[str, Any]]
) -> int:
    """Return the number of a schema. Delta has none, so each new one gets the next."""
    mine = (SchemaVersion.table_id == table.id, SchemaVersion.table_uuid == library.uuid_of(table))
    query = select(SchemaVersion.schema_id).where(*mine)
    # Two tasks can read versions of the same table, and must not give out the same number.
    await session.execute(
        select(TrackedTable.id).where(TrackedTable.id == table.id).with_for_update()
    )
    found = await session.scalar(query.where(SchemaVersion.fields == fields))
    if found is not None:
        return found
    last = await session.scalar(select(func.max(SchemaVersion.schema_id)).where(*mine))
    number = 0 if last is None else last + 1
    session.add(
        SchemaVersion(
            table_id=table.id, table_uuid=library.uuid_of(table), schema_id=number, fields=fields
        )
    )
    await session.flush()
    return number


async def save_version(
    session: AsyncSession, table: TrackedTable, version: int, facts: VersionFacts
) -> None:
    """Keep the totals and schema of a Delta version."""
    schema_id = await _schema_id(session, table, facts.fields)
    await session.execute(
        update(Snapshot)
        .where(*_of(table), Snapshot.snapshot_id == str(version))
        .values(totals="known", schema_id=schema_id, **asdict(facts.numbers))
        .execution_options(synchronize_session=False)
    )
    await session.commit()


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
    session: AsyncSession,
    table: TrackedTable,
    snapshot_row: int,
    files: int,
    data: bytes,
    searches: ColumnSearches,
) -> None:
    """Keep the file list of a snapshot with what searches open, and drop the oldest lists."""
    await session.execute(
        insert(FileList)
        .values(snapshot_row=snapshot_row, files=files, data=data, searches=asdict(searches))
        .on_conflict_do_nothing()
    )
    of_table = (
        select(FileList.snapshot_row).join(Snapshot).where(Snapshot.table_id == table.id).subquery()
    )
    newest = (
        select(FileList.snapshot_row)
        .join(Snapshot)
        .where(Snapshot.table_id == table.id)
        # The current one is what most pages show, however old its list is.
        .order_by(
            Snapshot.is_current.desc(), FileList.created_at.desc(), FileList.snapshot_row.desc()
        )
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
) -> tuple[int, int, Sequence[Snapshot]]:
    """Return how many snapshots are known, how many can still be read, and some of them.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    counts = select(func.count(), func.count().filter(Snapshot.totals == "not_read"))
    total, unread = (await session.execute(counts.where(*_of(table)))).one()
    found = await session.scalars(
        select(Snapshot)
        .where(*_of(table))
        .order_by(Snapshot.committed_at.desc(), Snapshot.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return total, unread, found.all()


async def get_snapshot(session: AsyncSession, table_id: int, snapshot_id: str) -> Snapshot:
    """Return one snapshot of a table.

    Args:
        session: Database session.
        table_id: The table in the library.
        snapshot_id: Its id, or "current".

    Raises:
        NotFoundError: The table is not in the library, or no inspection has found the snapshot.
    """
    table = await library.get_table(session, table_id)
    wanted = (
        Snapshot.is_current if snapshot_id == "current" else Snapshot.snapshot_id == snapshot_id
    )
    found = await session.scalar(select(Snapshot).where(*_of(table), wanted))
    if found is None:
        raise NotFoundError("No inspection has found this version")
    return found


async def get_files(session: AsyncSession, snapshot: Snapshot) -> bytes | None:
    """Return the stored file list of a snapshot, if there is one."""
    return await session.scalar(select(FileList.data).where(FileList.snapshot_row == snapshot.id))


async def get_searches(session: AsyncSession, snapshot: Snapshot) -> dict[str, Any] | None:
    """Return what searches have to open, if the files of the snapshot were listed."""
    found: dict[str, Any] | None = await session.scalar(
        select(FileList.searches).where(FileList.snapshot_row == snapshot.id)
    )
    return found


async def _line(
    session: AsyncSession, table: TrackedTable, *columns: InstrumentedAttribute[Any]
) -> list[Row[Any]]:
    """Return some columns of the snapshots that lead to the current one, oldest first.

    Other branches are left out, and so are snapshots that were rolled back.
    """
    needed = (Snapshot.snapshot_id, Snapshot.parent_id, Snapshot.is_current)
    rows = (await session.execute(select(*needed, *columns).where(*_of(table)))).all()
    left = {row.snapshot_id: row for row in rows}
    row = next((each for each in rows if each.is_current), None)
    found = []
    while row is not None:
        found.append(row)
        # Taken out, so that damaged metadata can't lead in a circle.
        del left[row.snapshot_id]
        row = left.get(row.parent_id)
    return found[::-1]


async def get_trend(session: AsyncSession, table_id: int) -> tuple[int, Sequence[Row[Any]]]:
    """Return how many versions lead to the current one, and the totals of the newest, oldest first.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    line = await _line(
        session,
        table,
        Snapshot.committed_at,
        Snapshot.data_files,
        Snapshot.delete_files,
        Snapshot.bytes,
        Snapshot.stored_rows,
        Snapshot.rows,
    )
    return len(line), line[-TREND_LIMIT:]


async def get_schema_steps(session: AsyncSession, table_id: int) -> list[Step]:
    """Return how a table's schema changed, oldest first. The last step is how it is now.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    mine = (SchemaVersion.table_id == table.id, SchemaVersion.table_uuid == library.uuid_of(table))
    found = await session.scalars(select(SchemaVersion).where(*mine))
    schemas = {each.schema_id: each.fields for each in found}
    latest = (table.details or {}).get("schema_id")
    line = await _line(session, table, Snapshot.committed_at, Snapshot.schema_id)
    versions = [
        Version(row.snapshot_id, row.committed_at, row.schema_id, row.parent_id is None)
        for row in line
    ]
    return trace(versions, schemas, latest)


async def get_version_columns(session: AsyncSession, snapshot: Snapshot) -> list[Column] | None:
    """Return the columns of a snapshot with the fields inside them, or None if unknown."""
    fields = await session.scalar(
        select(SchemaVersion.fields).where(
            SchemaVersion.table_id == snapshot.table_id,
            SchemaVersion.table_uuid == snapshot.table_uuid,
            SchemaVersion.schema_id == snapshot.schema_id,
        )
    )
    return None if fields is None else list_columns(fields)


async def get_columns(session: AsyncSession, snapshot: Snapshot) -> list[Column]:
    """Return the columns of a snapshot, without the fields inside them.

    Those of the newest schema, if this snapshot's was not read.
    """
    found = await session.scalar(
        select(SchemaVersion.fields)
        .where(
            SchemaVersion.table_id == snapshot.table_id,
            SchemaVersion.table_uuid == snapshot.table_uuid,
        )
        .order_by((SchemaVersion.schema_id == snapshot.schema_id).desc().nulls_last())
        .order_by(SchemaVersion.schema_id.desc())
        .limit(1)
    )
    return [each for each in list_columns(found or []) if each.parent is None]


async def keep_files(session: AsyncSession, snapshots: Sequence[Snapshot]) -> list[Snapshot]:
    """Make the stored lists of some snapshots the last to be dropped.

    Returns:
        The snapshots that have no stored list.
    """
    kept = await session.scalars(
        update(FileList)
        .where(FileList.snapshot_row.in_([each.id for each in snapshots]))
        .values(created_at=func.now())
        .returning(FileList.snapshot_row)
        .execution_options(synchronize_session=False)
    )
    stored = set(kept)
    await session.commit()
    return [each for each in snapshots if each.id not in stored]


async def get_schema_changes(
    session: AsyncSession, before: Snapshot, after: Snapshot
) -> list[Change] | None:
    """Return how the schema of one snapshot differs from another's, or None if unknown."""
    if before.schema_id is None or after.schema_id is None:
        return None
    if before.schema_id == after.schema_id:
        return []
    found = await session.scalars(
        select(SchemaVersion).where(
            SchemaVersion.table_id == after.table_id,
            SchemaVersion.table_uuid == after.table_uuid,
            SchemaVersion.schema_id.in_([before.schema_id, after.schema_id]),
        )
    )
    columns = {each.schema_id: list_columns(each.fields) for each in found}
    if len(columns) < 2:
        return None
    return compare(columns[before.schema_id], columns[after.schema_id])
