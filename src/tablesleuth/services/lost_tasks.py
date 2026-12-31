"""Marks tasks as failed when the worker that ran them, or the queue they were in, is gone.

A worker that is killed can't say so, and Redis only hands its task out again after two hours. So a
running task gives a sign of life at intervals, and the API watches whether it still changes.

It compares signs with each other and never with the clock. After a computer has slept, every sign
is old although every worker is fine.

A waiting task gives no signs, but Redis has it, either in the queue or handed out to a worker.
When Redis has lost it, nothing would ever start it, and nobody could start the same one again.
"""

import asyncio
import logging
from datetime import datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import ACTIVE_STATUSES, BackgroundTask, TaskStatus
from tablesleuth.services import tasks

logger = logging.getLogger(__name__)

LOOK_SECONDS: Final = 15.0
# How often in a row a sign may be the same. Workers send one every 15 seconds.
SAME_ALLOWED: Final = 4


class LostTaskWatch:
    """Remembers the last sign of life of every active task."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        """Create a watch that has seen nothing yet."""
        self._sessions = sessions
        self._seen: dict[int, tuple[datetime | None, int]] = {}

    async def look(self) -> None:
        """Compare every active task with the last look, and fail those that are lost."""
        active = await self._active()
        earlier, self._seen = self._seen, {}
        for task_id, status, sign in active:
            last_sign, count = earlier.get(task_id, (sign, 0))
            count = count + 1 if sign == last_sign else 1
            if count <= SAME_ALLOWED:
                self._seen[task_id] = (sign, count)
                continue
            async with self._sessions() as session:
                if await tasks.fail_lost(session, task_id, status, sign):
                    logger.warning("Task %d is lost, and was %s", task_id, status.value)

    async def _active(self) -> list[tuple[int, TaskStatus, datetime | None]]:
        """Return the running tasks, and the waiting ones that Redis doesn't have."""
        query = select(
            BackgroundTask.id,
            BackgroundTask.status,
            BackgroundTask.heartbeat_at,
            BackgroundTask.celery_task_id,
        ).where(BackgroundTask.status.in_(ACTIVE_STATUSES))
        async with self._sessions() as session:
            rows = [row.tuple() for row in await session.execute(query)]
        if any(status is TaskStatus.PENDING for _, status, _, _ in rows):
            try:
                known = await tasks.queued()
            except Exception as exc:
                # They may all still be there.
                logger.warning("Could not look at the queue: %s", type(exc).__name__)
                rows = [row for row in rows if row[1] is TaskStatus.RUNNING]
            else:
                rows = [row for row in rows if row[1] is TaskStatus.RUNNING or row[3] not in known]
        return [(task_id, status, sign) for task_id, status, sign, _ in rows]

    async def run(self) -> None:
        """Keep looking until cancelled."""
        while True:
            try:
                await self.look()
            except Exception as exc:
                # Starts over: while the database is away, workers can't send a sign either.
                self._seen.clear()
                logger.warning("Could not look for lost tasks: %s", type(exc).__name__)
            await asyncio.sleep(LOOK_SECONDS)
