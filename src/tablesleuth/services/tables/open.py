"""Finds out what kind of table is at a path, and opens it."""

import re
from dataclasses import dataclass
from typing import Final

from deltalake import DeltaTable
from pyarrow.fs import FileSelector, FileSystem, FileType
from pyiceberg.table import Table

from tablesleuth.schemas.tables import TableFormat
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.storage import ReadOnlyFileIO, open_iceberg_metadata, rules
from tablesleuth.services.storage.aws import delta_options
from tablesleuth.services.tables.delta_log import DeltaLog, read_log

# Written by tables without a catalog as v3, and by tables with one as 00003-<uuid>.
_METADATA_FILE: Final = re.compile(r"(?:v(\d+)|(\d+)-[^/]+?)(?:\.gz)?\.metadata\.json")


class AmbiguousTableError(Exception):
    """It can't be told which metadata file is the current one. The message is safe to show."""


def _filesystem(location: str) -> tuple[FileSystem, str]:
    """Return the file system for a location that was already checked, and the path in it."""
    scheme, bucket, path = ReadOnlyFileIO.parse_location(location)
    return ReadOnlyFileIO().fs_by_scheme(scheme, bucket), path


def find_format(location: str) -> TableFormat:
    """Return what kind of table is at a location that was already checked.

    Raises:
        NotFoundError: There is no table.
    """
    if location.endswith(".metadata.json"):
        return "iceberg"
    filesystem, folder = _filesystem(location)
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


def open_delta(path: str) -> OpenDelta:
    """Open the current version of a Delta table."""
    location = rules().resolve(path).rstrip("/")
    table = DeltaTable(location, storage_options=delta_options(location))
    # After opening, so that the log has at least the version that was opened.
    return OpenDelta(location, table, read_log(*_filesystem(location), table.version()))


def open_iceberg(path: str) -> Table:
    """Open an Iceberg table from its folder or one of its metadata files."""
    location = rules().resolve(path)
    if not location.endswith(".metadata.json"):
        location = newest_metadata(location.rstrip("/"))
    return open_iceberg_metadata(location)
