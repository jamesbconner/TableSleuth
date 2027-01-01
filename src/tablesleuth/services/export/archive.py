"""Writes the database and the settings as one ZIP file, while it is being downloaded.

Nothing is stored here on the way: a container has little room, and a database can be large.
"""

import asyncio
import io
import logging
import os
import zipfile
from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing, asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy.engine import make_url

from tablesleuth import __version__
from tablesleuth.config import settings
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.connections.catalogs import read_catalogs
from tablesleuth.services.connections.run import call
from tablesleuth.services.export.settings_files import catalog_file, environment_file

logger = logging.getLogger(__name__)

CHUNK: Final = 256 * 1024
# In the format that pg_restore reads, which is also compressed. It gives up when something else
# keeps a table locked.
DUMP: Final = ("pg_dump", "--format=custom", "--no-owner", "--lock-wait-timeout=10s")

_README: Final = """\
TableSleuth {version}, {time:%Y-%m-%d %H:%M} UTC

database.dump   Everything about your tables: the library, history, findings, limits and speed tests
settings.env    The settings, for the file .env
pyiceberg.yaml  Your catalogs, for the file config/.pyiceberg.yaml. Missing if there are none

To see the data on a PC, start TableSleuth there, with this version or a newer one. Then run:

    uv run python make.py restore THIS-FILE.zip

Only do that with a file that you downloaded yourself: one that somebody else made or changed can
run code in your database. Your settings stay as they are. Copy what you need from the other two
files yourself.

Left out, because it is secret or could be:

{left_out}

Also not in it: column profiles, sample rows and results of the SQL page, which are only kept for a
short time, and settings that the application doesn't know, such as the ports.

It names your tables, columns and files, and has the SQL that you ran. Share it with care.
"""


class CopyFailedError(Exception):
    """The database can't be copied. The message is safe to show."""


def _login(address: str) -> dict[str, str]:
    """Return a database's address as PostgreSQL's programs read it, out of sight of others.

    Raises:
        CopyFailedError: It has an option that can't be passed on. Without it, the connection could
            be less safe than the user wants.
    """
    url = make_url(address)
    if unknown := sorted(set(url.query) - {"ssl"}):
        raise CopyFailedError(f"DATABASE_URL has options that pg_dump doesn't get: {unknown}")
    found = {
        "PGHOST": url.host,
        "PGPORT": url.port,
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": url.database,
        # The driver's name for it. The values are the same.
        "PGSSLMODE": url.query.get("ssl"),
    }
    return {name: str(value) for name, value in found.items() if value is not None}


@asynccontextmanager
async def _dumping() -> AsyncGenerator[asyncio.subprocess.Process]:
    """Run pg_dump, and stop it when nobody wants its output any more."""
    environment = {**os.environ, **_login(settings.database_url), "PGCONNECT_TIMEOUT": "10"}
    try:
        # Its errors go to our own log.
        process = await asyncio.create_subprocess_exec(
            *DUMP, stdout=asyncio.subprocess.PIPE, env=environment
        )
    except OSError:
        raise CopyFailedError("pg_dump is missing. The Docker image has it") from None
    try:
        yield process
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


class _Pipe(io.RawIOBase):
    """Takes what the ZIP file writes, until it is sent."""

    def __init__(self) -> None:
        self._waiting = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self._waiting += data
        return len(data)

    def take(self) -> bytes:
        taken = bytes(self._waiting)
        self._waiting.clear()
        return taken


async def _texts() -> Mapping[str, str]:
    """Return the files beside the database."""
    environment, left_out = environment_file(settings)
    try:
        catalogs, more = catalog_file(await call("Catalog file", read_catalogs))
    except ConnectionFailedError:
        # It can't be told apart what in it is secret.
        catalogs, more = "", ["the whole catalog file, because it has a mistake"]
    names = "\n".join(f"- {name}" for name in (*left_out, *more))
    readme = _README.format(version=__version__, time=datetime.now(UTC), left_out=names)
    files = {"README.txt": readme, "settings.env": environment, "pyiceberg.yaml": catalogs}
    return {name: text for name, text in files.items() if text}


async def _write() -> AsyncGenerator[bytes]:
    pipe = _Pipe()
    texts = await _texts()
    async with _dumping() as process:
        assert process.stdout is not None
        # Waits for the first part, so that an error can still be reported as one.
        part = await process.stdout.read(CHUNK)
        if not part:
            raise CopyFailedError("The database could not be copied. The log of the API says why")
        with zipfile.ZipFile(pipe, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, text in texts.items():
                archive.writestr(name, text)
            entry = zipfile.ZipInfo("database.dump", datetime.now(UTC).timetuple()[:6])
            with archive.open(entry, "w", force_zip64=True) as file:
                while part:
                    file.write(part)
                    yield pipe.take()
                    part = await process.stdout.read(CHUNK)
                if await process.wait():
                    # Ends the download without its last part, which the browser notices.
                    raise CopyFailedError("The copy of the database broke off")
        yield pipe.take()


async def open_copy() -> AsyncGenerator[bytes]:
    """Start a copy of the database and the settings, and return it piece by piece.

    Raises:
        CopyFailedError: The database can't be copied.
    """
    pieces = _write()
    first = await anext(pieces)

    async def everything() -> AsyncGenerator[bytes]:
        async with aclosing(pieces):
            yield first
            async for piece in pieces:
                yield piece

    return everything()
