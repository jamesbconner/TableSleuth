"""Marks tasks as failed when the worker that ran them has disappeared.

A worker that is killed can't say so, and Redis only hands its task out again after two hours. So a
running task gives a sign of life at intervals, and the API watches whether it still changes.

It compares signs with each other and never with the clock. After a computer has slept, every sign
is old although every worker is fine.
"""

import asyncio
import logging
from datetime import datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tablesleuth.db import BackgroundTask, TaskStatus
from tablesleuth.services import tasks

logger = logging.getLogger(__name__)

LOOK_SECONDS: Final = 15.0
# How often in a row a sign may be the same. Workers send one every 15 seconds.
SAME_ALLOWED: Final = 4


class LostTaskWatch:
    """Remembers the last sign of life of every running task."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        """Create a watch that has seen nothing yet."""
        self._sessions = sessions
        self._seen: dict[int, tuple[datetime | None, int]] = {}

    async def look(self) -> None:
        """Compare every running task with the last look, and fail those that are lost."""
        query = select(BackgroundTask.id, BackgroundTask.heartbeat_at).where(
            BackgroundTask.status == TaskStatus.RUNNING
        )
        async with self._sessions() as session:
            running = [row.tuple() for row in await session.execute(query)]

        earlier, self._seen = self._seen, {}
        for task_id, sign in running:
            last_sign, count = earlier.get(task_id, (sign, 0))
            count = count + 1 if sign == last_sign else 1
            if count <= SAME_ALLOWED:
                self._seen[task_id] = (sign, count)
                continue
            async with self._sessions() as session:
                if await tasks.fail_lost(session, task_id, sign):
                    logger.warning("Task %d is lost: its worker stopped", task_id)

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
