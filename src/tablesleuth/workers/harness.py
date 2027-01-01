"""Runs the body of a background task and keeps its record up to date."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tablesleuth.config import settings
from tablesleuth.db import ACTIVE_STATUSES, BackgroundTask, TaskStatus
from tablesleuth.schemas.task import LogLevel
from tablesleuth.services import tasks

logger = logging.getLogger(__name__)

CANCEL_CHECK_SECONDS: Final = 1.0
# The API counts a task as lost after a minute without one, see services/lost_tasks.py.
HEARTBEAT_SECONDS: Final = 15.0
PROGRESS_INTERVAL_SECONDS: Final = 0.25
TIME_LIMIT_SECONDS: Final = 3600.0


class TaskFailedError(Exception):
    """The work can't be done. The message is shown to the user, unlike that of other errors."""


UNEXPECTED: Final = "Failed for an unexpected reason. The worker's log has the details"
DISK_FULL: Final = "The disk with TableSleuth's database is full"
# PostgreSQL's code for it.
_DISK_FULL_STATE: Final = "53100"


def _explain(error: BaseException) -> str:
    """Return what the user may see of an error."""
    if isinstance(error, TaskFailedError):
        return str(error)
    if isinstance(error, DBAPIError) and getattr(error.orig, "sqlstate", None) == _DISK_FULL_STATE:
        return DISK_FULL
    return UNEXPECTED


class TaskRun:
    """What a running task uses to report back."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], task_id: int) -> None:
        """Create the reporter for one task."""
        self.sessions = sessions
        self.task_id = task_id
        self._last_progress = float("-inf")
        self._message = ""

    async def progress(self, current: int, total: int, message: str) -> None:
        """Report progress. Cheap to call often: updates that follow too quickly are skipped.

        A message that differs from the last one is a new step, which also goes into the log.
        """
        now = time.monotonic()
        is_new = message != self._message
        too_soon = now - self._last_progress < PROGRESS_INTERVAL_SECONDS
        if current < total and too_soon and not is_new:
            return
        self._last_progress, self._message = now, message
        async with self.sessions() as session:
            await tasks.set_progress(session, self.task_id, current, total, message)
        if is_new:
            await self.log(message)

    async def log(self, message: str, level: LogLevel = "info") -> None:
        """Add a line to the task's log."""
        async with self.sessions() as session:
            await tasks.add_log(session, self.task_id, level, message)


# Does the task's work, and returns a summary of the result to keep.
Work = Callable[[TaskRun], Awaitable[dict[str, Any]]]


async def _until_cancelled(sessions: async_sessionmaker[AsyncSession], task_id: int) -> None:
    """Return once the task is no longer active, because it was cancelled."""
    query = select(BackgroundTask.status).where(BackgroundTask.id == task_id)
    while True:
        await asyncio.sleep(CANCEL_CHECK_SECONDS)
        try:
            async with sessions() as session:
                if await session.scalar(query) not in ACTIVE_STATUSES:
                    return
        except Exception as exc:
            # The work may not need the database right now, so it carries on.
            logger.warning("Task %d: cancel check failed: %s", task_id, type(exc).__name__)


async def _give_signs_of_life(sessions: async_sessionmaker[AsyncSession], task_id: int) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_SECONDS)
        try:
            async with sessions() as session:
                await tasks.send_heartbeat(session, task_id)
        except Exception as exc:
            logger.warning("Task %d: heartbeat failed: %s", task_id, type(exc).__name__)


async def _stop(*running: asyncio.Future[Any]) -> None:
    for future in running:
        future.cancel()
    await asyncio.gather(*running, return_exceptions=True)


async def _run(task_id: int, work: Work) -> None:
    # See db/session.py.
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as session:
            if not await tasks.start(session, task_id):
                logger.info("Task %d is no longer active, so it was not run", task_id)
                return

        started = time.monotonic()
        working = asyncio.ensure_future(work(TaskRun(sessions, task_id)))
        cancelled = asyncio.ensure_future(_until_cancelled(sessions, task_id))
        alive = asyncio.ensure_future(_give_signs_of_life(sessions, task_id))
        try:
            await asyncio.wait(
                {working, cancelled},
                timeout=TIME_LIMIT_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
            finished = working.done()
        finally:
            await _stop(working, cancelled, alive)

        async with sessions() as session:
            if not finished:
                # No effect when the task was cancelled, because that is already its final state.
                message = f"Stopped after {TIME_LIMIT_SECONDS:.0f} seconds, the longest allowed"
                await tasks.finish(session, task_id, TaskStatus.FAILED, message)
            elif error := working.exception():
                logger.error("Task %d failed", task_id, exc_info=error)
                message = _explain(error)
                await tasks.add_log(session, task_id, "error", message)
                await tasks.finish(session, task_id, TaskStatus.FAILED, message)
            else:
                took = time.monotonic() - started
                await tasks.add_log(session, task_id, "info", f"Completed in {took:,.1f} seconds")
                await tasks.finish(
                    session, task_id, TaskStatus.COMPLETED, "Completed", working.result()
                )
    finally:
        await engine.dispose()


def run_task(task_id: int, work: Work) -> None:
    """Run a task from start to finish. Every Celery task calls this and nothing else.

    Cancelling and the time limit take effect when ``work`` next awaits something, so blocking
    calls belong in a thread.

    Args:
        task_id: The id of the task's record.
        work: Does the work. An exception it raises marks the task as failed.
    """
    asyncio.run(_run(task_id, work))
