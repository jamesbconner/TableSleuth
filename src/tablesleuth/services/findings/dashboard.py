"""Brings together what matters about all tables."""

from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from sqlalchemy import ColumnElement, and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import Finding, Inspection, TrackedTable
from tablesleuth.services.findings.facts import LEVELS

FINDINGS_SHOWN: Final = 50
CHANGES_SHOWN: Final = 10


@dataclass(frozen=True)
class OpenFinding:
    """An open finding, with its table."""

    table_id: int
    table_name: str
    rule: str
    level: str
    title: str
    subject: str
    first_seen_at: datetime


@dataclass(frozen=True)
class RecentChange:
    """Something that inspections noticed."""

    kind: Literal["found", "resolved", "new_versions"]
    table_id: int
    table_name: str
    at: datetime
    # Of the finding. None for new versions.
    title: str | None = None
    versions: int | None = None


@dataclass(frozen=True)
class NotChecked:
    """A table of which the state is not known, or no longer."""

    table_id: int
    table_name: str
    reason: str


@dataclass(frozen=True)
class Dashboard:
    """What matters about all tables."""

    tables: int
    # How many open findings there are of each level.
    levels: dict[str, int]
    # The worst ones.
    findings: list[OpenFinding]
    changes: list[RecentChange]
    not_checked: list[NotChecked]


# A table that was created again has findings of the one before, which no longer matter.
_OF_TABLE: Final[ColumnElement[bool]] = and_(
    Finding.table_id == TrackedTable.id,
    Finding.table_uuid == func.coalesce(TrackedTable.report["table_id"].astext, ""),
)
_OPEN: Final[ColumnElement[bool]] = and_(Finding.seen, Finding.dismissed_level.is_(None))
_TITLE: Final = Finding.content["title"].astext


async def _open_findings(session: AsyncSession) -> tuple[dict[str, int], list[OpenFinding]]:
    joined = select(Finding).join(TrackedTable, _OF_TABLE).where(_OPEN).subquery()
    rows = await session.execute(select(joined.c.level, func.count()).group_by(joined.c.level))
    counts = {level: count for level, count in rows}  # noqa: C416 - mypy knows rows only as rows
    found = await session.execute(
        select(
            Finding.table_id,
            TrackedTable.name,
            Finding.rule,
            Finding.level,
            _TITLE,
            Finding.subject,
            Finding.first_seen_at,
        )
        .join(TrackedTable, _OF_TABLE)
        .where(_OPEN)
        .order_by(
            case({level: place for place, level in enumerate(LEVELS)}, value=Finding.level).desc(),
            func.lower(TrackedTable.name),
            Finding.id,
        )
        .limit(FINDINGS_SHOWN)
    )
    return {level: counts.get(level, 0) for level in LEVELS}, [OpenFinding(*row) for row in found]


async def _findings_by_time(
    session: AsyncSession, kind: Literal["found", "resolved"]
) -> list[RecentChange]:
    time = Finding.first_seen_at if kind == "found" else Finding.resolved_at
    found = await session.execute(
        select(Finding.table_id, TrackedTable.name, time, _TITLE)
        .join(TrackedTable, _OF_TABLE)
        .where(time.is_not(None))
        .order_by(time.desc())
        .limit(CHANGES_SHOWN)
    )
    return [
        RecentChange(kind, table_id, name, at, title=title) for table_id, name, at, title in found
    ]


async def _changes(session: AsyncSession) -> list[RecentChange]:
    inspections = await session.execute(
        select(
            Inspection.table_id, TrackedTable.name, Inspection.finished_at, Inspection.new_snapshots
        )
        .join(TrackedTable)
        .where(Inspection.new_snapshots > 0)
        .order_by(Inspection.finished_at.desc())
        .limit(CHANGES_SHOWN)
    )
    changes = [
        *await _findings_by_time(session, "found"),
        *await _findings_by_time(session, "resolved"),
        *(
            RecentChange("new_versions", table, name, at, versions=count)
            for table, name, at, count in inspections
        ),
    ]
    return sorted(changes, key=lambda each: each.at, reverse=True)[:CHANGES_SHOWN]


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
    levels, findings = await _open_findings(session)
    return Dashboard(
        tables=await session.scalar(select(func.count()).select_from(TrackedTable)) or 0,
        levels=levels,
        findings=findings,
        changes=await _changes(session),
        not_checked=await _not_checked(session),
    )
