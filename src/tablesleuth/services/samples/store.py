"""Keeps samples in Redis for an hour.

They are the only thing TableSleuth reads that is the user's data and not a description of it, so
they never go into the database or its backups.
"""

from typing import Final

import redis.asyncio as aioredis
from pydantic import ValidationError

from tablesleuth.config import settings
from tablesleuth.schemas.samples import Sample

KEEP_SECONDS: Final = 3600


def _key(task_id: int) -> str:
    return f"tablesleuth:sample:{task_id}"


async def save_sample(task_id: int, sample: Sample) -> None:
    """Keep the rows that a task read."""
    async with aioredis.from_url(settings.redis_url) as client:
        await client.set(_key(task_id), sample.model_dump_json(), ex=KEEP_SECONDS)


async def get_sample(task_id: int) -> Sample | None:
    """Return the rows that a task read, or nothing when they are gone."""
    async with aioredis.from_url(settings.redis_url) as client:
        found = await client.get(_key(task_id))
    if found is None:
        return None
    try:
        return Sample.model_validate_json(found)
    except ValidationError:
        # From before an update of TableSleuth. It can be read again.
        return None
