"""Endpoints for what can be skipped in a Parquet file."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.skipping import SkipCheck, SkipRequest
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import skipping
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.queries import TooLongError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(prefix="/parquet/checks", tags=["parquet"])


@router.post("", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def check_file(
    session: Session,
    request: SkipRequest,
    path: Annotated[str, Query(min_length=1, max_length=2000)],
    catalog: Annotated[str | None, Query(max_length=200)] = None,
    table: Annotated[int | None, Query(description="The table in the library it is from")] = None,
) -> BackgroundTask:
    """Find out in the background which parts of a Parquet file can't have a value."""
    try:
        return await skipping.start(session, path, catalog, table, request)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except TooLongError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/{task_id}")
async def get_check(session: Session, task_id: int) -> SkipCheck:
    """Return what a check found."""
    try:
        return await skipping.get_check(session, task_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
