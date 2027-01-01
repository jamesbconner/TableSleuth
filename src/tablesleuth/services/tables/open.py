"""Finds out what kind of table is at a path, and opens it."""

import re
from dataclasses import dataclass, field
from typing import Final

from deltalake import DeltaTable
from pyarrow.fs import FileSelector, FileSystem, FileType
from pyiceberg.table import Table
from pyiceberg.typedef import EMPTY_DICT, Properties

from tablesleuth.schemas.tables import TableFormat
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.storage import ReadOnlyFileIO, open_iceberg_metadata, rules
from tablesleuth.services.storage.aws import delta_options
from tablesleuth.services.tables.delta_log import DeltaLog, read_log

# Written by tables without a catalog as v3, and by tables with one as 00003-<uuid>.
_METADATA_FILE: Final = re.compile(r"(?:v(\d+)|(\d+)-[^/]+?)(?:\.gz)?\.metadata\.json")


def is_metadata_file(name: str) -> bool:
    """Tell whether a file in the folder ``metadata`` describes a version of an Iceberg table."""
    return _METADATA_FILE.fullmatch(name) is not None


class AmbiguousTableError(Exception):
    """It can't be told which metadata file is the current one. The message is safe to show."""


def _filesystem(location: str, properties: Properties = EMPTY_DICT) -> tuple[FileSystem, str]:
    """Return the file system for a location that was already checked, and the path in it."""
    scheme, bucket, path = ReadOnlyFileIO.parse_location(location)
    return ReadOnlyFileIO(properties).fs_by_scheme(scheme, bucket), path


def find_format(location: str, properties: Properties = EMPTY_DICT) -> TableFormat:
    """Return what kind of table is at a location that was already checked.

    Args:
        location: The table's folder, or an Iceberg metadata file.
        properties: The settings for S3 of its catalog, if it is from one.

    Raises:
        NotFoundError: There is no table.
    """
    if location.endswith(".metadata.json"):
        return "iceberg"
    filesystem, folder = _filesystem(location, properties)
    log, metadata = filesystem.get_file_info([f"{folder}/_delta_log", f"{folder}/metadata"])
    # First, because a Delta table can also write Iceberg metadata for other readers.
    if log.type == FileType.Directory:
        return "delta"
    if metadata.type == FileType.Directory:
        return "iceberg"
    raise NotFoundError("There is no Iceberg or Delta table at this path")


def newest_metadata(location: str) -> str:
    """Return an Iceberg table's newest metadata file.

    Raises:
        NotFoundError: There is none.
        AmbiguousTableError: Two have the same number, which happens when a write failed halfway.
    """
    filesystem, folder = _filesystem(location)
    found: dict[int, list[str]] = {}
    for file in filesystem.get_file_info(FileSelector(f"{folder}/metadata")):
        if match := _METADATA_FILE.fullmatch(file.base_name):
            found.setdefault(int(match[1] or match[2]), []).append(file.base_name)
    if not found:
        raise NotFoundError("There is no Iceberg or Delta table at this path")
    newest = found[max(found)]
    if len(newest) > 1:
        raise AmbiguousTableError(
            "It has more than one newest metadata file, and only its catalog knows which one is "
            "current. Open it through the catalog, or give the path of the metadata file"
        )
    return f"{location}/metadata/{newest[0]}"


@dataclass(frozen=True)
class OpenDelta:
    """The current version of a Delta table, with its log."""

    location: str
    table: DeltaTable
    log: DeltaLog
    # The settings for S3 of its catalog. They can have the credentials.
    properties: Properties = field(default_factory=dict, repr=False)

    def at(self, version: int) -> DeltaTable:
        """Open another version of it."""
        options = delta_options(self.location, self.properties)
        return DeltaTable(self.location, version=version, storage_options=options)


def open_delta(path: str, properties: Properties = EMPTY_DICT) -> OpenDelta:
    """Open the current version of a Delta table.

    Args:
        path: Its folder.
        properties: The settings for S3 of its catalog, if it is from one.

    Raises:
        ConnectionFailedError: The catalog signs in to S3 in a way that delta-rs can't.
    """
    if any(properties.get(name) for name in ("s3.role-arn", "client.role-arn")):
        raise ConnectionFailedError(
            "Delta tables can't be read from a catalog that uses its own AWS role"
        )
    location = rules().resolve(path).rstrip("/")
    table = DeltaTable(location, storage_options=delta_options(location, properties))
    # After opening, so that the log has at least the version that was opened.
    log = read_log(*_filesystem(location, properties), table.version())
    return OpenDelta(location, table, log, dict(properties))


def open_iceberg(path: str) -> Table:
    """Open an Iceberg table from its folder or one of its metadata files."""
    location = rules().resolve(path)
    if not location.endswith(".metadata.json"):
        location = newest_metadata(location.rstrip("/"))
    return open_iceberg_metadata(location)
