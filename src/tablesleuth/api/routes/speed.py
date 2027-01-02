"""Endpoints for speed tests."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.config import settings
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.inspections import SNAPSHOT_ID, SnapshotInfo
from tablesleuth.schemas.speed import (
    RUNS_OFFERED,
    SpeedChoice,
    SpeedKind,
    SpeedRequest,
    SpeedTestInfo,
    SpeedTests,
)
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import console, inspection, speed
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.queries import TooLongError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(prefix="/tables/{table_id}/speed-tests", tags=["speed tests"])

SnapshotQuery = Annotated[str, Query(pattern=SNAPSHOT_ID)]


@router.get("")
async def list_speed_tests(session: Session, table_id: int) -> SpeedTests:
    """Return the speed tests of a table, newest first, and the kinds that there are."""
    try:
        found = await speed.list_tests(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    return SpeedTests(
        kinds=[SpeedKind.model_validate(kind) for kind in speed.KINDS.values()],
        own_queries=settings.sql_console,
        runs=list(RUNS_OFFERED),
        tests=[SpeedTestInfo.model_validate(each) for each in found],
    )


@router.get("/choice")
async def get_choice(
    session: Session, table_id: int, before: SnapshotQuery, after: SnapshotQuery
) -> SpeedChoice:
    """Return two snapshots, and the columns that both have."""
    try:
        old = await inspection.get_snapshot(session, table_id, before)
        new = await inspection.get_snapshot(session, table_id, after)
    except NotFoundError as exc:
        raise http_error(exc) from None
    return SpeedChoice(
        before=SnapshotInfo.model_validate(old),
        after=SnapshotInfo.model_validate(new),
        columns=await speed.columns_of(session, old, new),
    )


@router.post("", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def start_speed_test(
    session: Session,
    table_id: int,
    before: SnapshotQuery,
    after: SnapshotQuery,
    request: SpeedRequest,
) -> BackgroundTask:
    """Run the same query on two snapshots in the background, several times each."""
    try:
        old = await inspection.get_snapshot(session, table_id, before)
        new = await inspection.get_snapshot(session, table_id, after)
        return await speed.start(session, old, new, request)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except console.TurnedOffError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    except (TooLongError, console.RefusedError, speed.WrongQueryError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None
