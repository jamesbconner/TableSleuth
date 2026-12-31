"""Background task endpoints."""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.task import TaskDetail, TaskSummary
from tablesleuth.services import tasks

router = APIRouter(prefix="/tasks", tags=["tasks"])

NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "There is no such task")


@router.get("", response_model=list[TaskSummary])
async def list_tasks(
    session: Session,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    table_id: Annotated[int | None, Query(description="Only the tasks of this table")] = None,
) -> Sequence[BackgroundTask]:
    """List the newest tasks first."""
    return await tasks.list_tasks(session, limit, table_id)


@router.post("/test", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def start_test_task(session: Session) -> BackgroundTask:
    """Start a ten second task that only counts, to check that background work gets done."""
    try:
        return await tasks.enqueue(session, "test")
    except tasks.QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/{task_id}", response_model=TaskDetail)
async def get_task(session: Session, task_id: int) -> BackgroundTask:
    """Return one task with its log."""
    try:
        return await tasks.get_task(session, task_id)
    except tasks.TaskNotFoundError:
        raise NOT_FOUND from None


@router.post("/{task_id}/cancel", response_model=TaskSummary)
async def cancel_task(session: Session, task_id: int) -> BackgroundTask:
    """Cancel a waiting or running task."""
    try:
        return await tasks.cancel(session, task_id)
    except tasks.TaskNotFoundError:
        raise NOT_FOUND from None
    except tasks.TaskStateError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(session: Session, task_id: int) -> None:
    """Delete the record of a finished task."""
    try:
        await tasks.delete_task(session, task_id)
    except tasks.TaskNotFoundError:
        raise NOT_FOUND from None
    except tasks.TaskStateError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
