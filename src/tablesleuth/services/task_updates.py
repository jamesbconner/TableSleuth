"""Tells the API's WebSocket clients, through Redis, that a task has changed.

A message holds only the task's id. The state is in PostgreSQL, so a lost message can delay the
page but never leave it showing something wrong.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Final

import redis.asyncio as aioredis

from tablesleuth.config import settings

logger = logging.getLogger(__name__)

CHANNEL: Final = "tablesleuth:task-updates"
# Without Redis, a task that reports often would mostly wait for it. So one try is short, and after
# a failed one there are none for a moment.
PUBLISH_SECONDS: Final = 1.0
PAUSE_SECONDS: Final = 10.0


@dataclass
class _Pause:
    until: float = float("-inf")


_pause = _Pause()


async def publish(task_id: int, *, important: bool = False) -> None:
    """Announce that a task has changed. A failure is logged, as the change itself is saved.

    Args:
        task_id: The task.
        important: Try even after a failure, because no later change would make up for this one.
    """
    if not important and time.monotonic() < _pause.until:
        return
    try:
        async with (
            asyncio.timeout(PUBLISH_SECONDS),
            aioredis.from_url(settings.redis_url) as client,
        ):
            await client.publish(CHANNEL, str(task_id))
    except Exception as exc:
        _pause.until = time.monotonic() + PAUSE_SECONDS
        logger.warning("Could not announce a task change: %s", type(exc).__name__)


@asynccontextmanager
async def subscribe() -> AsyncIterator[AsyncIterator[int]]:
    """Listen for changes.

    Yields:
        The ids of changed tasks, starting from the moment the block is entered.
    """
    async with aioredis.from_url(settings.redis_url) as client, client.pubsub() as pubsub:
        await pubsub.subscribe(CHANNEL)

        async def task_ids() -> AsyncIterator[int]:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    yield int(message["data"])

        yield task_ids()
