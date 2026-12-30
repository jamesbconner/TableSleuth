"""Tells the API's WebSocket clients, through Redis, that a task has changed.

A message holds only the task's id. The state is in PostgreSQL, so a lost message can delay the
page but never leave it showing something wrong.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final

import redis.asyncio as aioredis

from tablesleuth.config import settings

logger = logging.getLogger(__name__)

CHANNEL: Final = "tablesleuth:task-updates"


async def publish(task_id: int) -> None:
    """Announce that a task has changed. A failure is logged, as the change itself is saved."""
    try:
        async with aioredis.from_url(settings.redis_url) as client:
            await client.publish(CHANNEL, str(task_id))
    except Exception as exc:
        logger.warning("Could not announce a change to task %d: %s", task_id, type(exc).__name__)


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
