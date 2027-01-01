"""Creates background tasks and changes their state.

Every change is a single UPDATE that only matches an active task, so a task that is completed,
failed or cancelled stays that way whatever arrives afterwards.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import ColumnElement, cast, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from tablesleuth.config import settings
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


async def _change(
    session: AsyncSession, task_id: int, *conditions: ColumnElement[bool], **values: Any
) -> bool:
    """Update an active task and announce it.

    Returns False when the task is no longer active, or doesn't meet the other conditions.
    """
    changed = await session.scalar(
        update(BackgroundTask)
        .where(
            BackgroundTask.id == task_id, BackgroundTask.status.in_(ACTIVE_STATUSES), *conditions
        )
        .values(**values)
        .returning(BackgroundTask.id)
    )
    await session.commit()
    if changed is None:
        return False
    await task_updates.publish(task_id, important="completed_at" in values)
    return True


async def list_tasks(
    session: AsyncSession, limit: int, table_id: int | None = None
) -> Sequence[BackgroundTask]:
    """Return the newest tasks first, without their logs. Of all tables, or of one."""
    query = (
        select(BackgroundTask)
        .options(defer(BackgroundTask.event_log, raiseload=True))
        .order_by(BackgroundTask.id.desc())
        .limit(limit)
    )
    if table_id is not None:
        query = query.where(BackgroundTask.table_id == table_id)
    return (await session.scalars(query)).all()


@dataclass(frozen=True)
class TaskPage:
    """A part of the tasks that match, and how many there are in all."""

    total: int
    tasks: Sequence[BackgroundTask]


async def find_tasks(
    session: AsyncSession,
    limit: int,
    offset: int,
    status: TaskStatus | None = None,
    task_type: str | None = None,
) -> TaskPage:
    """Return some of the tasks with a status and of a type, the newest first, without logs."""
    wanted = []
    if status is not None:
        wanted.append(BackgroundTask.status == status)
    if task_type is not None:
        wanted.append(BackgroundTask.task_type == task_type)
    total = await session.scalar(select(func.count(BackgroundTask.id)).where(*wanted))
    found = await session.scalars(
        select(BackgroundTask)
        .options(defer(BackgroundTask.event_log, raiseload=True))
        .where(*wanted)
        .order_by(BackgroundTask.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return TaskPage(total=total or 0, tasks=found.all())


async def get_task(session: AsyncSession, task_id: int) -> BackgroundTask:
    """Return one task with its log.

    Raises:
        TaskNotFoundError: There is no such task.
    """
    task = await session.get(BackgroundTask, task_id, populate_existing=True)
    if task is None:
        raise TaskNotFoundError
    return task


async def _record(
    session: AsyncSession, task_type: str, table_id: int | None, arguments: dict[str, str]
) -> int | None:
    """Save a new task. Returns None when the table has the same one already active."""
    created = await session.scalar(
        insert(BackgroundTask)
        .values(
            celery_task_id=str(uuid.uuid4()),
            task_type=task_type,
            table_id=table_id,
            arguments=arguments,
            status=TaskStatus.PENDING,
        )
        .on_conflict_do_nothing()
        .returning(BackgroundTask.id)
    )
    await session.commit()
    return created


async def _active_id(
    session: AsyncSession, task_type: str, table_id: int | None, arguments: dict[str, str]
) -> int | None:
    """Return the active task of this type for a table, with the same arguments."""
    return await session.scalar(
        select(BackgroundTask.id).where(
            BackgroundTask.table_id == table_id,
            BackgroundTask.task_type == task_type,
            BackgroundTask.arguments == arguments,
            BackgroundTask.status.in_(ACTIVE_STATUSES),
        )
    )


async def enqueue(
    session: AsyncSession,
    task_type: str,
    table_id: int | None = None,
    arguments: dict[str, str] | None = None,
) -> BackgroundTask:
    """Record a new task and queue it for a worker.

    Args:
        session: Database session.
        task_type: Which task to run. The Celery task is named ``tablesleuth.<task_type>``.
        table_id: The table in the library that the task works on.
        arguments: What else the task has to know, such as a snapshot.

    Returns:
        The new task, or the one that is already active for this table.

    Raises:
        QueueUnavailableError: Redis can't be reached. The task is recorded as failed.
    """
    arguments = arguments or {}
    # Saved first, because a worker can start before this function continues.
    while (created := await _record(session, task_type, table_id, arguments)) is None:
        active = await _active_id(session, task_type, table_id, arguments)
        # It can finish between the two questions. Then there is room for a new one.
        if active is not None:
            return await get_task(session, active)
    task = await get_task(session, created)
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


async def queued() -> str:
    """Return everything that Redis keeps about tasks that wait or are handed out, as text."""
    async with aioredis.from_url(settings.redis_url, decode_responses=True) as client:
        waiting = await client.lrange(celery_app.conf.task_default_queue, 0, -1)
        handed_out = await client.hvals("unacked")
    return "\n".join(str(each) for each in [*waiting, *handed_out])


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
        heartbeat_at=func.now(),
    )


async def send_heartbeat(session: AsyncSession, task_id: int) -> None:
    """Record that the worker is still there. Not announced, as nobody sees it."""
    await session.execute(
        update(BackgroundTask)
        .where(BackgroundTask.id == task_id, BackgroundTask.status.in_(ACTIVE_STATUSES))
        .values(heartbeat_at=func.now())
    )
    await session.commit()


async def fail_lost(
    session: AsyncSession, task_id: int, status: TaskStatus, last_sign: datetime | None
) -> bool:
    """Mark a task as failed, unless it has started or its worker has given a new sign of life."""
    message = (
        "The worker stopped before the task was done"
        if status is TaskStatus.RUNNING
        else "The queue was lost before the task started. Start it again"
    )
    return await _change(
        session,
        task_id,
        BackgroundTask.status == status,
        BackgroundTask.heartbeat_at.is_not_distinct_from(last_sign),
        status=TaskStatus.FAILED,
        progress_message=message,
        event_log=_with_log("error", message),
        completed_at=func.now(),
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


def _with_log(level: LogLevel, message: str) -> ColumnElement[Any]:
    """Return a task's log with one more line."""
    event = TaskEvent(time=datetime.now(UTC), level=level, message=message)
    line = cast(literal(json.dumps([event.model_dump(mode="json")])), JSONB)
    return BackgroundTask.event_log.op("||")(line)


async def add_log(session: AsyncSession, task_id: int, level: LogLevel, message: str) -> None:
    """Add a line to a task's log."""
    await _change(session, task_id, event_log=_with_log(level, message))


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
    # Progress says which step is going on, so the last one leaves it below the total.
    done = {"progress_current": BackgroundTask.progress_total}
    return await _change(
        session,
        task_id,
        **(done if status is TaskStatus.COMPLETED else {}),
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
