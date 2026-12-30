"""Creates background tasks and changes their state.

Every change is a single UPDATE that only matches an active task, so a task that is completed,
failed or cancelled stays that way whatever arrives afterwards.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import cast, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from tablesleuth.db import ACTIVE_STATUSES, BackgroundTask, TaskStatus
from tablesleuth.schemas.task import LogLevel, TaskEvent
from tablesleuth.services import task_updates
from tablesleuth.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


class TaskNotFoundError(Exception):
    """There is no task with this id."""


class TaskStateError(Exception):
    """The task's state doesn't allow this."""


class QueueUnavailableError(Exception):
    """The task could not be queued, because Redis can't be reached."""


async def _change(session: AsyncSession, task_id: int, **values: Any) -> bool:
    """Update an active task and announce it. Returns False when the task is no longer active."""
    changed = await session.scalar(
        update(BackgroundTask)
        .where(BackgroundTask.id == task_id, BackgroundTask.status.in_(ACTIVE_STATUSES))
        .values(**values)
        .returning(BackgroundTask.id)
    )
    await session.commit()
    if changed is None:
        return False
    await task_updates.publish(task_id)
    return True


async def list_tasks(session: AsyncSession, limit: int) -> Sequence[BackgroundTask]:
    """Return the newest tasks first, without their logs."""
    tasks = await session.scalars(
        select(BackgroundTask)
        .options(defer(BackgroundTask.event_log, raiseload=True))
        .order_by(BackgroundTask.id.desc())
        .limit(limit)
    )
    return tasks.all()


async def get_task(session: AsyncSession, task_id: int) -> BackgroundTask:
    """Return one task with its log.

    Raises:
        TaskNotFoundError: There is no such task.
    """
    task = await session.get(BackgroundTask, task_id, populate_existing=True)
    if task is None:
        raise TaskNotFoundError
    return task


async def enqueue(session: AsyncSession, task_type: str) -> BackgroundTask:
    """Record a new task and queue it for a worker.

    Args:
        session: Database session.
        task_type: Which task to run. The Celery task is named ``tablesleuth.<task_type>``.

    Returns:
        The new task.

    Raises:
        QueueUnavailableError: Redis can't be reached. The task is recorded as failed.
    """
    task = BackgroundTask(
        celery_task_id=str(uuid.uuid4()), task_type=task_type, status=TaskStatus.PENDING
    )
    session.add(task)
    # Saved first, because a worker can start before this function continues.
    await session.commit()
    try:
        await asyncio.to_thread(
            celery_app.send_task,
            f"tablesleuth.{task_type}",
            args=[task.id],
            task_id=task.celery_task_id,
        )
    except Exception as exc:
        logger.warning("Could not queue task %d: %s", task.id, type(exc).__name__)
        await finish(session, task.id, TaskStatus.FAILED, "Could not be queued")
        raise QueueUnavailableError from exc
    await task_updates.publish(task.id)
    return await get_task(session, task.id)


async def start(session: AsyncSession, task_id: int) -> bool:
    """Mark a task as running.

    Returns:
        False when the task must not run: it was cancelled or deleted while it waited, or it had
        already finished and Celery delivered it twice.
    """
    status = await session.scalar(select(BackgroundTask.status).where(BackgroundTask.id == task_id))
    if status is TaskStatus.RUNNING:
        await add_log(session, task_id, "warning", "Restarted, because the worker stopped")
    return await _change(
        session,
        task_id,
        status=TaskStatus.RUNNING,
        progress_current=0,
        progress_total=0,
        progress_message="Starting",
    )


async def set_progress(
    session: AsyncSession, task_id: int, current: int, total: int, message: str
) -> None:
    """Record how far a task has got."""
    await _change(
        session,
        task_id,
        progress_current=current,
        progress_total=total,
        progress_message=message,
    )


async def add_log(session: AsyncSession, task_id: int, level: LogLevel, message: str) -> None:
    """Add a line to a task's log."""
    event = TaskEvent(time=datetime.now(UTC), level=level, message=message)
    line = cast(literal(json.dumps([event.model_dump(mode="json")])), JSONB)
    await _change(session, task_id, event_log=BackgroundTask.event_log.op("||")(line))


async def finish(
    session: AsyncSession,
    task_id: int,
    status: TaskStatus,
    message: str,
    result: dict[str, Any] | None = None,
) -> bool:
    """Record a task's final state.

    Returns:
        False when the task already had one, for example because it was cancelled meanwhile.
    """
    return await _change(
        session,
        task_id,
        status=status,
        progress_message=message,
        result_summary=result,
        completed_at=func.now(),
    )


async def cancel(session: AsyncSession, task_id: int) -> BackgroundTask:
    """Cancel a task. A worker that is running it notices and stops.

    Raises:
        TaskNotFoundError: There is no such task.
        TaskStateError: The task has already finished.
    """
    cancelled = await finish(session, task_id, TaskStatus.CANCELLED, "Cancelled")
    task = await get_task(session, task_id)
    if not cancelled:
        raise TaskStateError("This task has already finished")
    return task


async def delete_task(session: AsyncSession, task_id: int) -> None:
    """Delete the record of a finished task.

    Raises:
        TaskNotFoundError: There is no such task.
        TaskStateError: The task is still active.
    """
    deleted = await session.scalar(
        delete(BackgroundTask)
        .where(BackgroundTask.id == task_id, BackgroundTask.status.not_in(ACTIVE_STATUSES))
        .returning(BackgroundTask.id)
    )
    await session.commit()
    if deleted is None:
        await get_task(session, task_id)
        raise TaskStateError("Cancel this task before deleting it")
    await task_updates.publish(task_id)
