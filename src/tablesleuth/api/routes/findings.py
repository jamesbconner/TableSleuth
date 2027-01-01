"""Endpoints for what is wrong with tables."""

from typing import Annotated

from fastapi import APIRouter, Query

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import http_error
from tablesleuth.db import Finding
from tablesleuth.schemas.dashboard import DashboardInfo, RecentChangeInfo, RecentChanges
from tablesleuth.schemas.findings import (
    FindingChanges,
    FindingInfo,
    TableFindings,
    UncheckedRule,
)
from tablesleuth.services import findings
from tablesleuth.services.connections import NotFoundError

router = APIRouter(tags=["findings"])


@router.get("/tables/{table_id}/findings")
async def list_findings(session: Session, table_id: int) -> TableFindings:
    """List a table's findings, also those that are resolved or dismissed."""
    try:
        found = await findings.list_findings(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    check = await findings.last_check(session, table_id)
    unchecked = (check.unchecked if check else None) or []
    return TableFindings(
        checked_at=check.finished_at if check else None,
        unchecked=[UncheckedRule.model_validate(each) for each in unchecked],
        findings=[FindingInfo.model_validate(each) for each in found],
    )


@router.get("/dashboard")
async def get_dashboard(session: Session) -> DashboardInfo:
    """Count the open findings of all tables and what changed lately."""
    return DashboardInfo.model_validate(await findings.get_dashboard(session))


@router.get("/changes")
async def list_changes(
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    search: Annotated[str, Query(max_length=500, description="Part of a table's name")] = "",
) -> RecentChanges:
    """List what inspections noticed in the last 7 days, newest first."""
    counts = await findings.count_changes(session, search)
    found = await findings.list_changes(session, limit, search)
    return RecentChanges(
        total=counts.total, changes=[RecentChangeInfo.model_validate(each) for each in found]
    )


@router.patch("/findings/{finding_id}", response_model=FindingInfo)
async def change_finding(session: Session, finding_id: int, changes: FindingChanges) -> Finding:
    """Dismiss a finding with a note, or restore it. A dismissed one returns when it gets worse."""
    try:
        if changes.dismissed:
            return await findings.dismiss(session, finding_id, changes.note or None)
        return await findings.restore(session, finding_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
