"""Runs DuckDB with only what a query needs: no other files, no downloads, no free SQL."""

import asyncio
import logging
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlsplit

import duckdb
from pyiceberg.typedef import Properties

from tablesleuth.config import settings
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.connections.errors import NO_PERMISSION, explain, on_one_line
from tablesleuth.services.storage import LocationRules
from tablesleuth.services.storage.aws import bucket_region, s3_defaults, without_empty

logger = logging.getLogger(__name__)

EXTENSIONS: Final = ("httpfs", "avro", "iceberg", "delta")
TEXT_LENGTH: Final = 200
INTERRUPT_AGAIN_SECONDS: Final = 0.2

# Which addresses on S3 may be read is decided by AWS's permissions, as everywhere in the app.
# DuckDB needs the certificates to connect.
_SCHEMES: Final = ("s3://", "s3a://", "s3n://")
_CERTIFICATES: Final = "/etc/ssl/certs/"
_ON_S3: Final = (*_SCHEMES, _CERTIFICATES)

_ELSEWHERE: Final = (
    "A file that it needs is missing or not in the table's own folder, where DuckDB looks"
)

# Parts of what DuckDB says. The first match counts.
_BY_TEXT: Final = [
    ("403", NO_PERMISSION),
    ("Forbidden", NO_PERMISSION),
    ("AccessDenied", NO_PERMISSION),
    ("404", "A file that it needs doesn't exist"),
    ("No files found", "A file that it needs doesn't exist"),
    ("Cannot open file", _ELSEWHERE),
    ("incompatible paths", _ELSEWHERE),
]


@dataclass(frozen=True)
class Scan:
    """What to read: a table function with its arguments, and where it may look."""

    function: str
    arguments: list[Any]
    # On S3 or in a local folder, after checking that it may be read.
    location: str
    # The settings for S3 of its catalog. They can have the credentials.
    properties: Properties = field(default_factory=dict, repr=False)

    @property
    def on_s3(self) -> bool:
        """Whether it is on S3."""
        return self.location.startswith("s3://")

    @property
    def bucket(self) -> str:
        """The bucket, if it is on S3."""
        return self.location.removeprefix("s3://").split("/")[0]


def quote(text: str) -> str:
    """Write a text for SQL, where it can't be passed as an argument."""
    return "'" + text.replace("'", "''") + "'"


def quote_name(name: str) -> str:
    """Write a column's name for SQL."""
    return '"' + name.replace('"', '""') + '"'


def written_out(scan: Scan) -> str:
    """Return the SQL that reads something, for where it can't have arguments."""
    first, *others = scan.function.split("?")
    values = [quote(each) if isinstance(each, str) else str(int(each)) for each in scan.arguments]
    return first + "".join(map("".join, zip(values, others, strict=True)))


def shorten(value: str) -> str:
    """Return the SQL that writes a value as text, and cuts it when it is long."""
    text = f"CAST({value} AS VARCHAR)"
    return f"if(length({text}) > {TEXT_LENGTH}, left({text}, {TEXT_LENGTH}) || '…', {text})"


def _first(properties: Properties, *names: str) -> str | None:
    return next((str(properties[name]) for name in names if properties.get(name)), None)


def _secret(scan: Scan) -> str:
    """Return how DuckDB signs in to S3 as PyIceberg does, as the options of a secret."""
    properties = {**s3_defaults(scan.properties), **without_empty(scan.properties)}
    if _first(properties, "s3.role-arn", "client.role-arn"):
        raise ConnectionFailedError("Rows can't be read from a catalog that uses its own AWS role")
    options = {
        "KEY_ID": _first(properties, "s3.access-key-id", "client.access-key-id"),
        "SECRET": _first(properties, "s3.secret-access-key", "client.secret-access-key"),
        "SESSION_TOKEN": _first(properties, "s3.session-token", "client.session-token"),
        "REGION": _first(properties, "s3.region", "client.region"),
    }
    if endpoint := _first(properties, "s3.endpoint"):
        address = urlsplit(endpoint)
        options |= {
            "ENDPOINT": address.netloc,
            "URL_STYLE": "path",
            "USE_SSL": "false" if address.scheme == "http" else "true",
        }
    else:
        options["REGION"] = bucket_region(scan.bucket)
    return ", ".join(f"{name} {quote(value)}" for name, value in options.items() if value)


def _in_bucket(bucket: str) -> list[str]:
    return [f"{scheme}{bucket}/" for scheme in _SCHEMES]


def _list(texts: Iterable[str]) -> str:
    return f"[{', '.join(quote(text) for text in texts)}]"


def _sign_in_to_each(connection: duckdb.DuckDBPyConnection, scans: Sequence[Scan]) -> None:
    """Sign in to each bucket as its own catalog does."""
    found: dict[str, str] = {}
    for scan in scans:
        secret = _secret(scan)
        if found.setdefault(scan.bucket, secret) != secret:
            raise ConnectionFailedError(
                "Two of these tables are in one bucket, but their catalogs sign in differently"
            )
    for number, (bucket, secret) in enumerate(found.items()):
        scope = f"SCOPE {_list(_in_bucket(bucket))}"
        _create(connection, f"CREATE SECRET bucket_{number} (TYPE s3, {scope}, {secret})")


def _create(connection: duckdb.DuckDBPyConnection, statement: str) -> None:
    try:
        connection.execute(statement)
    except duckdb.Error:
        # Its message can repeat the statement, and with it the keys. So not even the log gets it.
        raise ConnectionFailedError("DuckDB can't use the S3 settings of this catalog") from None


def _connect() -> duckdb.DuckDBPyConnection:
    config: dict[str, str | bool | int | float | list[str]] = {
        "memory_limit": settings.duckdb_memory_limit,
        "threads": settings.duckdb_threads,
        # Nothing here needs more than the memory, so no rows are written to disk.
        "temp_directory": "",
        # Or a name in a query could mean a variable of this program.
        "python_enable_replacements": False,
        "autoinstall_known_extensions": False,
        "autoload_known_extensions": False,
    }
    if settings.duckdb_extensions_dir:
        config["extension_directory"] = settings.duckdb_extensions_dir
    return duckdb.connect(config=config)


def _lock(connection: duckdb.DuckDBPyConnection, places: Iterable[str], *, cached: bool) -> None:
    """Allow nothing but reading these places, for good."""
    connection.execute("SET TimeZone = 'UTC'")
    connection.execute(f"SET enable_external_file_cache = {str(cached).lower()}")
    connection.execute(f"SET allowed_directories = {_list(places)}")
    connection.execute("SET enable_external_access = false")
    connection.execute("SET lock_configuration = true")


def _open(prepare: Callable[[duckdb.DuckDBPyConnection], None]) -> duckdb.DuckDBPyConnection:
    connection = _connect()
    try:
        for name in EXTENSIONS:
            connection.load_extension(name)
        prepare(connection)
    except BaseException:
        connection.close()
        raise
    return connection


def _folders(rules: LocationRules) -> list[str]:
    # A table can have files in any folder that may be read.
    return [f"{path}/" for path in rules.actual_folders]


def open_for(scan: Scan, rules: LocationRules, *, cached: bool = True) -> duckdb.DuckDBPyConnection:
    """Open a connection that can only read, and only where it has to.

    Args:
        scan: What it is for.
        rules: Which folders it may read.
        cached: Keep what was read in memory for the next query. Not for measuring.

    Raises:
        ConnectionFailedError: There is no way to sign in.
    """

    def prepare(connection: duckdb.DuckDBPyConnection) -> None:
        if scan.on_s3:
            _create(connection, f"CREATE SECRET (TYPE s3, {_secret(scan)})")
        _lock(connection, _ON_S3 if scan.on_s3 else _folders(rules), cached=cached)

    return _open(prepare)


def open_for_all(
    scans: Sequence[Scan], rules: LocationRules, *, cached: bool = True
) -> duckdb.DuckDBPyConnection:
    """Open a connection for several tables, for SQL that this program didn't write.

    So on S3 it only reaches the buckets of these tables, and not all that AWS would allow.

    Args:
        scans: What it is for.
        rules: Which folders it may read.
        cached: Keep what was read in memory for the next query. Not for measuring.

    Raises:
        ConnectionFailedError: There is no way to sign in.
    """
    on_s3 = [scan for scan in scans if scan.on_s3]
    places = [place for scan in on_s3 for place in _in_bucket(scan.bucket)]
    if on_s3:
        places.append(_CERTIFICATES)
    if len(on_s3) < len(scans):
        places += _folders(rules)

    def prepare(connection: duckdb.DuckDBPyConnection) -> None:
        _sign_in_to_each(connection, on_s3)
        _lock(connection, places, cached=cached)

    return _open(prepare)


def _explain(error: Exception) -> str:
    """Return what the user should know about an error, without DuckDB's own words."""
    if not isinstance(error, duckdb.Error):
        return explain(error)
    if isinstance(error, duckdb.OutOfMemoryException):
        return "This needs more memory than DUCKDB_MEMORY_LIMIT allows"
    if isinstance(error, duckdb.PermissionException):
        return "It has files outside the places that TableSleuth may read"
    text = str(error)
    return next(
        (known for part, known in _BY_TEXT if part in text),
        "DuckDB can't read these rows",
    )


def _for_log(error: Exception) -> str:
    """Describe an error for the log, without values from the user's rows."""
    kind = type(error).__name__
    # These are about files. Others can repeat a value that could not be read.
    if isinstance(error, (duckdb.IOException, duckdb.PermissionException)):
        return on_one_line(f"{kind}: {error}")
    return kind


async def run[T](
    connection: duckdb.DuckDBPyConnection,
    work: Callable[[duckdb.DuckDBPyConnection], T],
    seconds: float,
) -> T:
    """Run queries in a thread, and stop them on a cancel or when they take too long.

    Args:
        connection: Closed at the end.
        work: Runs the queries.
        seconds: How long all of them may take.

    Raises:
        ConnectionFailedError: They failed or took too long.
    """
    running = asyncio.get_running_loop().run_in_executor(None, work, connection)
    try:
        async with asyncio.timeout(seconds):
            return await asyncio.shield(running)
    except TimeoutError:
        raise ConnectionFailedError(f"Stopped after {seconds:.0f} seconds") from None
    except Exception as exc:
        logger.warning("DuckDB failed: %s", _for_log(exc))
        raise ConnectionFailedError(_explain(exc)) from None
    finally:
        while not running.done():
            # More than once, because it does nothing between two queries.
            connection.interrupt()
            await asyncio.wait([running], timeout=INTERRUPT_AGAIN_SECONDS)
        # Read, or Python would complain that nobody did.
        running.exception()
        connection.close()


def install_extensions() -> None:
    """Download the extensions, if they are missing. For building the image and for tests."""
    with _connect() as connection:
        for name in EXTENSIONS:
            connection.install_extension(name)


if __name__ == "__main__":
    install_extensions()
    sys.stdout.write("The DuckDB extensions are installed\n")
