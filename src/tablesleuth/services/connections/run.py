"""Runs blocking calls to catalogs and AWS, with limits on how long they may take."""

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Final

from tablesleuth.services.connections.errors import (
    ConnectionFailedError,
    NotFoundError,
    explain,
)

logger = logging.getLogger(__name__)

TOTAL_SECONDS: Final = 40.0

# Threads of their own: a call that hangs can only hold up other connections.
_threads = ThreadPoolExecutor(max_workers=8, thread_name_prefix="connections")


async def call[T](name: str, function: Callable[[], T], seconds: float | None = None) -> T:
    """Run a function in a thread, and replace its errors by ones that may be shown.

    Args:
        name: What is connected to, for the log.
        function: The blocking call.
        seconds: How long it may take, if not as long as usual.

    Raises:
        ConnectionFailedError: It failed or took too long.
        NotFoundError: The function raised it.
    """
    try:
        async with asyncio.timeout(seconds or TOTAL_SECONDS):
            return await asyncio.get_running_loop().run_in_executor(_threads, function)
    except NotFoundError:
        raise
    except Exception as exc:
        # Names come from the browser and messages from servers. Neither may fake a log line.
        text = f"{name} failed: {type(exc).__name__}: {exc}"
        logger.warning("%s", text.replace("\r", " ").replace("\n", " "))
        raise ConnectionFailedError(explain(exc)) from None
