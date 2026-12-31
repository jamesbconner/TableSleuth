"""Puts together what is known about a table with what programs can do."""

from collections.abc import Sequence
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import Snapshot
from tablesleuth.schemas.tables import TableReport, read_source
from tablesleuth.schemas.version3 import Engine, Version3, Writer
from tablesleuth.services import inspection, library
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.findings import commands_for
from tablesleuth.services.inspection import Column
from tablesleuth.services.tables import summary_total, writer_of
from tablesleuth.services.version3.engines import CHECKED_ON, ENGINES, Family, KnownEngine

_LISTED: Final = 5


def _library_of(summary: dict[str, Any]) -> str | None:
    # "Apache Iceberg 1.12.0 (commit ...)", where the rest is of no use here.
    words = str(summary.get("iceberg-version", "")).split()
    return words[2] if words[:2] == ["Apache", "Iceberg"] and len(words) > 2 else None


def writers_of(snapshots: Sequence[Snapshot]) -> list[Writer]:
    """Return which programs wrote a table's versions, the latest first."""
    found: dict[tuple[str | None, str | None], Writer] = {}
    for each in snapshots:
        name, version = writer_of(each.summary), _library_of(each.summary)
        writer = found.setdefault(
            (name, version),
            Writer(name=name, library=version, versions=0, last_at=each.committed_at),
        )
        writer.versions += 1
        writer.last_at = max(writer.last_at, each.committed_at)
    return sorted(found.values(), key=lambda each: each.last_at, reverse=True)


def _families(snapshots: Sequence[Snapshot]) -> set[Family]:
    found: set[Family] = set()
    for each in snapshots:
        if str(each.summary.get("engine-name", "")).lower() == "spark":
            found.add("spark")
        elif "trino_query_id" in each.summary:
            found.add("trino")
    return found


def _kind(column: Column) -> str:
    return column.type.partition("<")[0]


def _meaning(engine: KnownEngine, columns: Sequence[Column], equality_deletes: int) -> list[str]:
    """Return what an engine's limits mean for a table with these columns and deletes."""
    found = []
    if names := [each.name for each in columns if _kind(each) in engine.unreadable_types]:
        more = f" and {len(names) - _LISTED} more" if len(names) > _LISTED else ""
        found.append(
            f"It doesn't support the types of these columns: {', '.join(names[:_LISTED])}{more}"
        )
    if equality_deletes and not engine.reads_equality_deletes:
        found.append("It doesn't support the equality deletes that this table has")
    return found


async def look_at(session: AsyncSession, table_id: int) -> Version3 | None:
    """Return what version 3 means for a table, or None when no inspection has read it.

    Raises:
        NotFoundError: The table is not in the library, or not an Iceberg table.
    """
    table = await library.get_table(session, table_id)
    report = TableReport.model_validate(table.report)
    if report.format != "iceberg":
        raise NotFoundError("Only Iceberg tables have this version")
    if table.details is None or report.format_version is None:
        return None
    snapshots = await inspection.snapshots_in_table(session, table)
    current = next((each for each in snapshots if each.is_current), None)
    # Without a version there is nothing in the table, so also no deletes.
    position, equality = (
        summary_total(current.summary, name) if current else 0
        for name in ("position-deletes", "equality-deletes")
    )
    columns = await inspection.get_columns(session, current) if current else []
    families = _families(snapshots)
    return Version3(
        format_version=int(report.format_version),
        position_deletes=position,
        equality_deletes=equality,
        writers=writers_of(snapshots),
        engines=[
            Engine(
                name=each.name,
                support=each.support,
                since=each.since,
                limits=list(each.limits),
                here=_meaning(each, columns, equality or 0),
                may_have_written=each.family in families,
                source=each.source,
            )
            for each in ENGINES
        ],
        checked_on=CHECKED_ON,
        command=commands_for(read_source(table.source), "iceberg").version_3,
    )
