"""Describes footers in a process of its own.

PyArrow can end the process it runs in when a file is damaged or made to do that, and no Python
code can catch it. Here that only ends a helper, and not the API.
"""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Final

from tablesleuth.services.parquet.footer import Description, UnreadableError, describe

# Together less than what a connection may take, because its thread waits here.
WAIT_SECONDS: Final = 10.0
SECONDS: Final = 15.0


class _Helper:
    """One process, started when it is first needed and again after it ended.

    It does one file at a time, so that when it ends, it is clear which file did it.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._pool: ProcessPoolExecutor | None = None

    def describe(self, footer: bytes, size: int, group: int | None) -> Description:
        if not self._lock.acquire(timeout=WAIT_SECONDS):
            raise UnreadableError("Other Parquet files are being read. Try again in a moment")
        try:
            if self._pool is None:
                # Not a fork: the API has threads, and a copy of it could hang.
                context = multiprocessing.get_context("spawn")
                self._pool = ProcessPoolExecutor(max_workers=1, mp_context=context)
            pool = self._pool
            # Made here, so that it is also deleted when the helper is ended.
            folder = TemporaryDirectory(prefix="tablesleuth-", ignore_cleanup_errors=True)
            try:
                with folder as name:
                    described = pool.submit(describe, footer, size, group, name)
                    return described.result(timeout=SECONDS)
            except BrokenProcessPool, TimeoutError:
                self._pool = None
                pool.kill_workers()
                raise UnreadableError("The footer of this Parquet file can't be read") from None
        finally:
            self._lock.release()


_helper = _Helper()


def describe_safely(footer: bytes, size: int, group: int | None) -> Description:
    """Describe a footer, whatever is in it. See ``footer.describe``.

    Raises:
        UnreadableError: It is damaged or encrypted, or takes too long.
    """
    return _helper.describe(footer, size, group)
