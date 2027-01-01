"""Brings together what matters about all tables."""

from dataclasses import dataclass
from typing import Final

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import Finding, Inspection, TrackedTable
from tablesleuth.services.findings.changes import OF_TABLE, RecentCounts, count_changes
from tablesleuth.services.findings.facts import LEVELS


@dataclass(frozen=True)
class NotChecked:
    """A table of which the state is not known, or no longer."""

    table_id: int
    table_name: str
    reason: str


@dataclass(frozen=True)
class TableLevels:
    """How many open findings of each level a table has."""

    table_id: int
    table_name: str
    low: int
    medium: int
    high: int


@dataclass(frozen=True)
class Dashboard:
    """What matters about all tables."""

    tables: int
    # How many open findings there are of each level.
    levels: dict[str, int]
    # Only tables that have any, the worst first.
    by_table: list[TableLevels]
    recent: RecentCounts
    not_checked: list[NotChecked]


_OPEN: Final[ColumnElement[bool]] = and_(Finding.seen, Finding.dismissed_level.is_(None))


async def _levels(session: AsyncSession) -> list[TableLevels]:
    def count(level: str) -> ColumnElement[int]:
        return func.count().filter(Finding.level == level)

    found = await session.execute(
        select(TrackedTable.id, TrackedTable.name, count("low"), count("medium"), count("high"))
        .join(Finding, OF_TABLE)
        .where(_OPEN)
        .group_by(TrackedTable.id)
        .order_by(
            count("high").desc(),
            count("medium").desc(),
            count("low").desc(),
            func.lower(TrackedTable.name),
            TrackedTable.id,
        )
    )
    return [TableLevels(*row) for row in found]


async def _not_checked(session: AsyncSession) -> list[NotChecked]:
    checked = (
        select(Inspection.id)
        .where(Inspection.table_id == TrackedTable.id, Inspection.unchecked.is_not(None))
        .exists()
    )
    unreadable = TrackedTable.report["result"].astext == "unreadable"
    found = await session.scalars(
        select(TrackedTable)
        .where(TrackedTable.check_error.is_not(None) | unreadable | ~checked)
        .order_by(func.lower(TrackedTable.name), TrackedTable.id)
    )

    def reason(table: TrackedTable) -> str:
        if table.check_error:
            return f"It could not be opened: {table.check_error}"
        if table.report["result"] == "unreadable":
            return "TableSleuth can't read it"
        return "No inspection has looked for problems yet"

    return [NotChecked(each.id, each.name, reason(each)) for each in found]


async def get_dashboard(session: AsyncSession) -> Dashboard:
    """Return what matters about all tables."""
    by_table = await _levels(session)
    return Dashboard(
        tables=await session.scalar(select(func.count()).select_from(TrackedTable)) or 0,
        levels={level: sum(getattr(each, level) for each in by_table) for level in LEVELS},
        by_table=by_table,
        recent=await count_changes(session),
        not_checked=await _not_checked(session),
    )
