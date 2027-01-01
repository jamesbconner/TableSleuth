"""Lists what inspections noticed lately, in all tables."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import Finding, Inspection, TrackedTable

RECENT: Final = timedelta(days=7)

# A table that was created again has findings of the one before, which no longer matter.
OF_TABLE: Final[ColumnElement[bool]] = and_(
    Finding.table_id == TrackedTable.id,
    Finding.table_uuid == func.coalesce(TrackedTable.report["table_id"].astext, ""),
)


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
class RecentCounts:
    """How much inspections noticed in the last days."""

    found: int
    resolved: int
    # Inspections that found new versions, not the versions.
    new_versions: int

    @property
    def total(self) -> int:
        """How many changes that are."""
        return self.found + self.resolved + self.new_versions


def _named(search: str) -> ColumnElement[bool]:
    return TrackedTable.name.icontains(search, autoescape=True)


async def count_changes(session: AsyncSession, search: str = "") -> RecentCounts:
    """Count what changed lately in the tables with a text in their name."""
    since = datetime.now(UTC) - RECENT
    found = await session.execute(
        select(
            func.count().filter(Finding.first_seen_at >= since),
            func.count().filter(Finding.resolved_at >= since),
        )
        .select_from(Finding)
        .join(TrackedTable, OF_TABLE)
        .where(_named(search))
    )
    versions = await session.scalar(
        select(func.count())
        .select_from(Inspection)
        .join(TrackedTable)
        .where(Inspection.new_snapshots > 0, Inspection.finished_at >= since, _named(search))
    )
    return RecentCounts(*found.one(), versions or 0)


async def _findings_by_time(
    session: AsyncSession, kind: Literal["found", "resolved"], limit: int, search: str
) -> list[RecentChange]:
    time = Finding.first_seen_at if kind == "found" else Finding.resolved_at
    found = await session.execute(
        select(Finding.table_id, TrackedTable.name, time, Finding.content["title"].astext)
        .join(TrackedTable, OF_TABLE)
        .where(time >= datetime.now(UTC) - RECENT, _named(search))
        .order_by(time.desc(), Finding.id.desc())
        .limit(limit)
    )
    return [
        RecentChange(kind, table_id, name, at, title=title) for table_id, name, at, title in found
    ]


async def list_changes(session: AsyncSession, limit: int, search: str = "") -> list[RecentChange]:
    """Return what changed lately in the tables with a text in their name, newest first."""
    inspections = await session.execute(
        select(
            Inspection.table_id, TrackedTable.name, Inspection.finished_at, Inspection.new_snapshots
        )
        .join(TrackedTable)
        .where(
            Inspection.new_snapshots > 0,
            Inspection.finished_at >= datetime.now(UTC) - RECENT,
            _named(search),
        )
        .order_by(Inspection.finished_at.desc(), Inspection.id.desc())
        .limit(limit)
    )
    # Each kind alone can fill the list.
    changes = [
        *await _findings_by_time(session, "found", limit, search),
        *await _findings_by_time(session, "resolved", limit, search),
        *(
            RecentChange("new_versions", table, name, at, versions=count)
            for table, name, at, count in inspections
        ),
    ]
    return sorted(changes, key=lambda each: each.at, reverse=True)[:limit]
