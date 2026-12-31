"""Keeps column profiles in Redis for a week.

They have values from the user's rows, so they never go into the database or its backups. Each
column is kept by itself, so that profiling another one adds to those that are there.
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Final

import redis.asyncio as aioredis
from pydantic import ValidationError

from tablesleuth.config import settings
from tablesleuth.schemas.profiles import ColumnProfile

KEEP: Final = timedelta(days=7)


def _key(subject: Sequence[str | int | None]) -> str:
    # Hashed, because a path can be long.
    digest = hashlib.sha256(json.dumps(list(subject)).encode()).hexdigest()
    return f"tablesleuth:profiles:{digest}"


async def save_profiles(
    subject: Sequence[str | int | None], profiles: Sequence[ColumnProfile]
) -> None:
    """Keep profiles, and replace earlier ones of the same columns.

    Args:
        subject: Which version of which table, or which file and how it is read.
        profiles: At least one.
    """
    key = _key(subject)
    async with aioredis.from_url(settings.redis_url) as client:
        await client.hset(key, mapping={each.name: each.model_dump_json() for each in profiles})
        await client.expire(key, KEEP)


async def get_profiles(subject: Sequence[str | int | None]) -> list[ColumnProfile]:
    """Return the profiles that are kept, by name."""
    async with aioredis.from_url(settings.redis_url) as client:
        kept = await client.hgetall(_key(subject))
    oldest = datetime.now(UTC) - KEEP
    found = []
    for value in kept.values():
        try:
            profile = ColumnProfile.model_validate_json(value)
        except ValidationError:
            # From before an update of TableSleuth. It can be read again.
            continue
        # Redis only knows when the last one was added.
        if profile.read_at > oldest:
            found.append(profile)
    return sorted(found, key=lambda each: each.name.lower())
