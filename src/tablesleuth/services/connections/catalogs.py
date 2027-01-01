"""Reads the user's catalog file, and lists what is in each catalog.

The file is read again every time, so a change to it needs no restart. PyIceberg's own
``load_catalog`` reads it once, and it lets a catalog name any class to load.
"""

import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any, Final, cast
from urllib.parse import quote

from botocore.exceptions import NoCredentialsError, NoRegionError
from pyiceberg.catalog import BOTOCORE_SESSION, Catalog
from pyiceberg.catalog.glue import GlueCatalog
from pyiceberg.catalog.rest import NAMESPACE_SEPARATOR_PROPERTY, PREFIX, RestCatalog
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import NoSuchNamespaceError, NoSuchTableError
from pyiceberg.io import FileIO
from pyiceberg.typedef import EMPTY_DICT
from pyiceberg.utils.config import Config
from requests import Session
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from tablesleuth.schemas.connections import CatalogInfo, CatalogKind, HiveTable
from tablesleuth.schemas.tables import CatalogSource
from tablesleuth.services.connections.errors import ConnectionFailedError, NotFoundError
from tablesleuth.services.connections.run import call
from tablesleuth.services.storage import ReadOnlyFileIO, rules
from tablesleuth.services.storage.aws import CONNECT_SECONDS, READ_SECONDS, aws_session

logger = logging.getLogger(__name__)

type Properties = dict[str, Any]

# Both only shape the addresses of requests.
SERVER_MAY_SET: Final = (PREFIX, NAMESPACE_SEPARATOR_PROPERTY)
# Temporary credentials for one table, which some servers hand out.
TABLE_MAY_SET: Final = (
    "s3.access-key-id",
    "s3.secret-access-key",
    "s3.session-token",
    "s3.region",
    "client.region",
)
READER: Final = "tablesleuth.services.storage.ReadOnlyFileIO"


def read_catalogs() -> dict[str, Properties]:
    """Return the properties of every catalog in the user's file, by name. Some are secret.

    Raises:
        ConnectionFailedError: The file has a mistake.
    """
    try:
        config = Config()
        return {name: config.get_catalog_config(name) or {} for name in config.get_known_catalogs()}
    except Exception as exc:
        # The error quotes the file, which can contain secrets. So not even the log gets it.
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        where = f" near line {mark.line + 1}" if mark else ""
        logger.warning("The catalog file can't be read%s: %s", where, type(exc).__name__)
        raise ConnectionFailedError(f"The catalog file has a mistake{where}") from None


def _kind(properties: Properties) -> CatalogKind:
    uri = str(properties.get("uri", ""))
    match str(properties.get("type", "")).lower():
        case "glue":
            return "glue"
        case "rest" | "" if uri.startswith("http"):
            return "s3tables" if properties.get("rest.signing-name") == "s3tables" else "rest"
        case "sql" | "" if uri.startswith("sqlite"):
            return "sqlite"
    return "unsupported"


class _OwnReader:
    """Makes a catalog read tables with our reader.

    PyIceberg gives the reader every property of the table and its server. One names the class to
    use, which could run any code, and others say where to connect to.
    """

    properties: Properties

    def _load_file_io(
        self, properties: Properties = EMPTY_DICT, location: str | None = None
    ) -> FileIO:
        sent: Properties = {key: properties[key] for key in TABLE_MAY_SET if key in properties}
        return ReadOnlyFileIO({**self.properties, **sent})


class _GlueCatalog(_OwnReader, GlueCatalog):
    pass


class _SqlCatalog(_OwnReader, SqlCatalog):
    pass


class _RestCatalog(_OwnReader, RestCatalog):
    """A REST catalog that doesn't trust its server, and gives up when that doesn't answer."""

    def _fetch_config(self) -> None:
        """Ask the server for its settings, and keep only the harmless ones.

        PyIceberg accepts any. One of them names a class to load, which could run any code, and
        others say where the credentials are sent.
        """
        own, uri = dict(self.properties), self.uri
        super()._fetch_config()
        sent = {key: self.properties[key] for key in SERVER_MAY_SET if key in self.properties}
        self.properties = {**own, **sent}
        self.uri = uri

    def _create_session(self) -> Session:
        session = super()._create_session()
        # PyIceberg sets no time limit. Every request goes through this method.
        session.request = partial(  # type: ignore[method-assign]
            session.request, timeout=(CONNECT_SECONDS, READ_SECONDS)
        )
        # Without these, PyIceberg fails with errors that don't say so.
        signer = getattr(session.get_adapter(self.uri), "_boto_session", None)
        if signer is not None:
            if signer.get_credentials() is None:
                raise NoCredentialsError
            if not (self.properties.get("rest.signing-region") or signer.region_name):
                raise NoRegionError
        return session


def _open_glue(name: str, properties: Properties) -> Catalog:
    limits = {BOTOCORE_SESSION: aws_session(), "glue.max-retries": 1}
    return _GlueCatalog(name, **{**properties, **limits})


def _open_rest(name: str, properties: Properties) -> Catalog:
    limits = {BOTOCORE_SESSION: aws_session(), "rest.sigv4.max-retries": 1}
    return _RestCatalog(name, **{**properties, **limits})


def _open_sqlite(name: str, properties: Properties) -> Catalog:
    try:
        file = make_url(properties["uri"]).database or ""
    except ArgumentError:
        file = ""
    path = Path(rules().resolve(file))
    if not path.is_file():
        raise ConnectionFailedError("The SQLite file doesn't exist")
    # PyIceberg would otherwise add its tables to the file.
    read_only = {
        "uri": f"sqlite:///file:{quote(path.as_posix(), safe='/:')}?mode=ro&uri=true",
        "init_catalog_tables": "false",
    }
    return _SqlCatalog(name, **{**properties, **read_only})


_OPENERS: Final[dict[CatalogKind, Callable[[str, Properties], Catalog]]] = {
    "glue": _open_glue,
    "s3tables": _open_rest,
    "rest": _open_rest,
    "sqlite": _open_sqlite,
}


def properties_of(name: str) -> tuple[CatalogKind, Properties]:
    """Return a catalog's kind and properties from the user's file.

    Raises:
        NotFoundError: The file has no catalog with this name.
    """
    catalogs = read_catalogs()
    if name not in catalogs:
        raise NotFoundError(f"There is no catalog named {name} in the configuration")
    return _kind(catalogs[name]), catalogs[name]


@contextmanager
def open_catalog(name: str) -> Iterator[Catalog]:
    """Open a catalog from the user's file, for reading.

    Raises:
        NotFoundError: The file has no catalog with this name.
        ConnectionFailedError: This type of catalog is not supported.
    """
    kind, properties = properties_of(name)
    opener = _OPENERS.get(kind)
    if opener is None:
        raise ConnectionFailedError("Only Glue, REST, S3 Tables and SQLite catalogs are supported")
    catalog = opener(name, properties)
    catalog.properties["py-io-impl"] = READER
    try:
        yield catalog
    finally:
        catalog.close()


async def list_catalogs() -> list[CatalogInfo]:
    """List the catalogs in the user's file, without connecting to them."""
    catalogs = await call("Catalog file", read_catalogs)
    return [CatalogInfo(name=name, kind=_kind(each)) for name, each in sorted(catalogs.items())]


async def list_namespaces(name: str, parent: Sequence[str] = ()) -> list[list[str]]:
    """List the namespaces directly under a parent, or the top ones."""

    def work() -> list[list[str]]:
        with open_catalog(name) as catalog:
            try:
                return sorted(list(each) for each in catalog.list_namespaces(tuple(parent)))
            except NoSuchNamespaceError:
                raise NotFoundError("There is no such namespace") from None

    return await call(f"Catalog {name}", work)


async def list_tables(name: str, namespace: Sequence[str]) -> list[str]:
    """List the names of the Iceberg tables in a namespace."""

    def work() -> list[str]:
        with open_catalog(name) as catalog:
            try:
                return sorted(each[-1] for each in catalog.list_tables(tuple(namespace)))
            except NoSuchNamespaceError:
                raise NotFoundError("There is no such namespace") from None

    return await call(f"Catalog {name}", work)


def open_reader(name: str | None, table: CatalogSource | None = None) -> ReadOnlyFileIO:
    """Return what reads files with a catalog's settings, or with none.

    Args:
        name: The catalog.
        table: A table to read the files of, instead of a catalog.

    Raises:
        NotFoundError: There is no such catalog or table.
        ConnectionFailedError: This type of catalog is not supported.
    """
    if table is not None:
        name = table.catalog
    if name is None:
        return ReadOnlyFileIO()
    kind, properties = properties_of(name)
    if table is None or kind not in ("rest", "s3tables"):
        return ReadOnlyFileIO(properties)
    # These servers can hand out credentials for one table only.
    with open_catalog(name) as catalog:
        try:
            # Every catalog is opened with this reader.
            return cast(ReadOnlyFileIO, catalog.load_table((*table.namespace, table.table)).io)
        except NoSuchTableError:
            raise NotFoundError("The catalog no longer has this table") from None


def _hive_table(found: dict[str, Any]) -> HiveTable | None:
    """Return a table from Glue, unless it is of another kind or not stored as Parquet."""
    parameters = found.get("Parameters", {})
    storage = found.get("StorageDescriptor", {})
    location = storage.get("Location")
    described = f"{parameters.get('classification', '')} {storage.get('InputFormat', '')}".lower()
    # Iceberg, Delta and Hudi also have Parquet files, but not every one of them counts.
    provider = parameters.get("spark.sql.sources.provider", "parquet").lower()
    other = "table_type" in parameters or provider != "parquet" or "hoodie" in described
    if other or not location or "parquet" not in described:
        return None
    keys = [str(key["Name"]) for key in found.get("PartitionKeys", [])]
    return HiveTable(name=found["Name"], location=location, partitioned_by=keys)


async def list_hive_tables(name: str, namespace: Sequence[str]) -> list[HiveTable]:
    """List the tables in a namespace that are folders of Parquet files. Only Glue has them."""

    def work() -> list[HiveTable]:
        with open_catalog(name) as catalog:
            if not isinstance(catalog, GlueCatalog):
                return []
            pages = catalog.glue.get_paginator("get_tables").paginate(DatabaseName=namespace[0])
            try:
                tables = [_hive_table(dict(each)) for page in pages for each in page["TableList"]]
            except catalog.glue.exceptions.EntityNotFoundException:
                raise NotFoundError("There is no such namespace") from None
        return sorted((each for each in tables if each), key=lambda each: each.name)

    return await call(f"Catalog {name}", work)
