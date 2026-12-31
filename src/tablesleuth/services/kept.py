"""Keeps rows of the user's tables in Redis for an hour.

They are the only thing TableSleuth reads that is the user's data and not a description of it, so
they never go into the database or its backups.
"""

from typing import Final

import redis.asyncio as aioredis
from pydantic import BaseModel, ValidationError

from tablesleuth.config import settings

KEEP_SECONDS: Final = 3600


def _key(kind: str, task_id: int) -> str:
    return f"tablesleuth:{kind}:{task_id}"


async def keep(kind: str, task_id: int, rows: BaseModel) -> None:
    """Keep the rows that a task read."""
    async with aioredis.from_url(settings.redis_url) as client:
        await client.set(_key(kind, task_id), rows.model_dump_json(), ex=KEEP_SECONDS)


async def find[T: BaseModel](kind: str, task_id: int, model: type[T]) -> T | None:
    """Return the rows that a task read, or nothing when they are gone."""
    async with aioredis.from_url(settings.redis_url) as client:
        found = await client.get(_key(kind, task_id))
    if found is None:
        return None
    try:
        return model.model_validate_json(found)
    except ValidationError:
        # From before an update of TableSleuth. It can be read again.
        return None
