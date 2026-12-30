"""Checks that the services TableSleuth depends on can be used."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Final

import redis.asyncio as aioredis
from sqlalchemy import text

from tablesleuth.config import settings
from tablesleuth.db.session import engine
from tablesleuth.schemas.health import ServiceName, ServiceStatus
from tablesleuth.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

CHECK_TIMEOUT_SECONDS: Final = 3.0
WORKER_REPLY_SECONDS: Final = 1.0


class NoWorkerError(Exception):
    """No Celery worker answered a ping."""


async def _query_database() -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _ping_redis() -> None:
    async with aioredis.from_url(settings.redis_url) as client:
        await client.ping()


async def _ping_worker() -> None:
    # One reply is enough; without the limit, every check waits the full time for more.
    replies = await asyncio.to_thread(
        celery_app.control.ping, timeout=WORKER_REPLY_SECONDS, limit=1
    )
    if not replies:
        raise NoWorkerError


async def _check(name: ServiceName, probe: Callable[[], Awaitable[None]]) -> ServiceStatus:
    """Run one probe. The reason for a failure is logged, as it can contain connection details."""
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            await probe()
    except NoWorkerError:
        return ServiceStatus(name=name, ok=False, error="No worker answered")
    except Exception as exc:
        logger.warning("%s check failed: %s: %s", name, type(exc).__name__, exc)
        return ServiceStatus(name=name, ok=False, error="Not reachable")
    return ServiceStatus(name=name, ok=True)


async def check_storage() -> list[ServiceStatus]:
    """Check the services the API itself can't work without.

    Returns:
        The state of the database and Redis.
    """
    return list(
        await asyncio.gather(_check("database", _query_database), _check("redis", _ping_redis))
    )


async def check_all() -> list[ServiceStatus]:
    """Check every service, including the background worker.

    Returns:
        The state of the database, Redis and the worker.
    """
    database, redis = await check_storage()
    if redis.ok:
        worker = await _check("worker", _ping_worker)
    else:
        # Workers are reached through Redis, so a ping would only wait and fail.
        worker = ServiceStatus(name="worker", ok=False, error="Can't be checked without Redis")
    return [database, redis, worker]
