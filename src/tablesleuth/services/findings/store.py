"""Keeps findings from one inspection to the next."""

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import Finding, Inspection, TrackedTable
from tablesleuth.services import library
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.findings.facts import LEVELS, Problem
from tablesleuth.services.findings.rules import RULES, Verdict


def _worse(level: str, than: str) -> bool:
    levels: list[str] = list(LEVELS)
    return levels.index(level) > levels.index(than)


def _content(rule: str, problem: Problem) -> dict[str, Any]:
    content = {"title": RULES[rule].title, **asdict(problem)}
    del content["level"], content["subject"]
    return content


async def save_verdict(
    session: AsyncSession, table: TrackedTable, verdict: Verdict, *, complete: bool
) -> None:
    """Add, update and resolve findings. The caller commits.

    Args:
        session: Database session.
        table: The table that was inspected.
        verdict: What the rules said.
        complete: Whether everything could be read. If not, nothing is resolved.
    """
    owner = {"table_id": table.id, "table_uuid": library.uuid_of(table)}
    mine = (Finding.table_id == table.id, Finding.table_uuid == library.uuid_of(table))
    # Locked, because the user can dismiss one at the same time.
    known = {
        (each.rule, each.subject): each
        for each in await session.scalars(select(Finding).where(*mine).with_for_update())
    }
    for rule, problem in verdict.problems:
        found = known.pop((rule, problem.subject), None)
        content = _content(rule, problem)
        if found is None:
            values = {**owner, "rule": rule, "subject": problem.subject}
            await session.execute(
                insert(Finding).values(**values, level=problem.level, content=content, seen=True)
            )
            continue
        if found.dismissed_level and _worse(problem.level, found.dismissed_level):
            found.dismissed_level = None
        found.level, found.content, found.seen = problem.level, content, True
        found.last_seen_at = func.now()
        found.resolved_at = None
    if not complete:
        return
    for gone in known.values():
        if gone.seen and gone.rule in verdict.checked:
            gone.seen = False
            gone.resolved_at = func.now()


async def list_findings(session: AsyncSession, table_id: int) -> list[Finding]:
    """Return a table's findings: open ones first, then by level and age.

    Raises:
        NotFoundError: The table is not in the library.
    """
    table = await library.get_table(session, table_id)
    found = await session.scalars(
        select(Finding)
        .where(Finding.table_id == table_id, Finding.table_uuid == library.uuid_of(table))
        .order_by(Finding.first_seen_at, Finding.id)
    )
    states = ("open", "dismissed", "resolved")
    levels: Sequence[str] = LEVELS
    return sorted(found, key=lambda each: (states.index(each.state), -levels.index(each.level)))


async def last_check(session: AsyncSession, table_id: int) -> Inspection | None:
    """Return the newest inspection that ran the rules."""
    return await session.scalar(
        select(Inspection)
        .where(Inspection.table_id == table_id, Inspection.unchecked.is_not(None))
        .order_by(Inspection.id.desc())
        .limit(1)
    )


async def _change(session: AsyncSession, finding_id: int, **values: Any) -> Finding:
    changed: Finding | None = await session.scalar(
        update(Finding).where(Finding.id == finding_id).values(**values).returning(Finding)
    )
    if changed is None:
        raise NotFoundError("There is no such finding")
    await session.commit()
    return changed


async def dismiss(session: AsyncSession, finding_id: int, note: str | None) -> Finding:
    """Hide a finding until it is restored or gets worse.

    Raises:
        NotFoundError: There is no such finding.
    """
    return await _change(session, finding_id, dismissed_level=Finding.level, note=note)


async def restore(session: AsyncSession, finding_id: int) -> Finding:
    """Show a dismissed finding again.

    Raises:
        NotFoundError: There is no such finding.
    """
    return await _change(session, finding_id, dismissed_level=None, note=None)
