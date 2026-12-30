"""Runs blocking calls to catalogs and AWS, with limits on how long they may take."""

import asyncio
import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Final

import botocore.session
from botocore.config import Config

from tablesleuth.services.connections.errors import (
    ConnectionFailedError,
    NotFoundError,
    explain,
)

logger = logging.getLogger(__name__)

CONNECT_SECONDS: Final = 5
READ_SECONDS: Final = 15
TOTAL_SECONDS: Final = 40.0

# Threads of their own: a call that hangs can only hold up other connections.
_threads = ThreadPoolExecutor(max_workers=8, thread_name_prefix="connections")


def aws_session() -> botocore.session.Session:
    """Return an AWS session whose clients give up instead of waiting for minutes."""
    session = botocore.session.Session()
    session.set_default_client_config(
        Config(
            connect_timeout=CONNECT_SECONDS,
            read_timeout=READ_SECONDS,
            retries={"max_attempts": 1, "mode": "standard"},
        )
    )
    # Other AWS tools read AWS_REGION, but botocore only knows AWS_DEFAULT_REGION.
    if region := os.environ.get("AWS_REGION"):
        session.set_config_variable("region", region)
    return session


async def call[T](name: str, function: Callable[[], T]) -> T:
    """Run a function in a thread, and replace its errors by ones that may be shown.

    Args:
        name: What is connected to, for the log.
        function: The blocking call.

    Raises:
        ConnectionFailedError: It failed or took too long.
        NotFoundError: The function raised it.
    """
    try:
        async with asyncio.timeout(TOTAL_SECONDS):
            return await asyncio.get_running_loop().run_in_executor(_threads, function)
    except NotFoundError:
        raise
    except Exception as exc:
        # Names come from the browser and messages from servers. Neither may fake a log line.
        text = f"{name} failed: {type(exc).__name__}: {exc}"
        logger.warning("%s", text.replace("\r", " ").replace("\n", " "))
        raise ConnectionFailedError(explain(exc)) from None
