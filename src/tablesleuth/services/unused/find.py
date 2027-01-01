"""Tells which files in a table's folder nothing uses, and what an Iceberg table uses.

A file on this list may get deleted, so a wrong one can destroy a table. Where something can't be
told for certain there is no list at all.
"""

import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from pyarrow.fs import FileSelector, FileType
from pyiceberg.io import FileIO
from pyiceberg.serializers import FromInputFile
from pyiceberg.table import Table
from pyiceberg.table.metadata import TableMetadata
from pyiceberg.table.snapshots import Snapshot

from tablesleuth.services.storage import LocationError, ReadOnlyFileIO, rules

# Like Iceberg's own default. The files of a write that is still going on look unused too.
WAIT: Final = timedelta(days=3)

_METADATA_FILE: Final = re.compile(r".+\.metadata\.json(\.gz)?")


class NotCertainError(Exception):
    """It can't be told which files are unused. The message is safe to show."""


@dataclass(frozen=True)
class StoredFile:
    """A file that is in the folder."""

    path: str
    bytes: int
    written_at: datetime


@dataclass(frozen=True)
class Folder:
    """A table's folder, and every file in it."""

    location: str
    files: dict[str, StoredFile]


@dataclass(frozen=True)
class Comparison:
    """The files that nothing uses, and what else the comparison showed."""

    unused: list[StoredFile]
    # Not used either, but too new to say so.
    recent: int
    # Used by the table, but not in its folder.
    elsewhere: int


def check_allowed(table: Table) -> None:
    """Refuse tables whose files other tables may use, or that hide their files.

    Raises:
        NotCertainError: It is one of those.
    """
    if re.match(r"s3[an]?://[^/]+--table-s3(/|$)", table.location()):
        raise NotCertainError("S3 Tables doesn't show single files, so they can't be compared")
    if table.properties.get("gc.enabled", "true").lower() == "false":
        raise NotCertainError(
            "The table's property gc.enabled is false, which means that other tables may use its "
            "files"
        )


def list_folder(table_location: str, io: FileIO) -> Folder:
    """List every file in a table's folder."""
    location = rules().resolve(table_location).rstrip("/")
    scheme, bucket, path = ReadOnlyFileIO.parse_location(location)
    # A listing has no scheme.
    start = "" if scheme == "file" else f"{scheme}://"
    found = io.fs_by_scheme(scheme, bucket).get_file_info(FileSelector(path, recursive=True))  # type: ignore[attr-defined]
    now = datetime.now(UTC)
    files = [
        StoredFile(start + each.path, each.size or 0, each.mtime or now)
        for each in found
        if each.type == FileType.File
    ]
    return Folder(location, {each.path: each for each in files})


def _resolved(locations: Iterable[str]) -> tuple[set[str], int]:
    """Return locations as they are in a listing, and how many can't be in one."""
    found, foreign = set(), 0
    for each in locations:
        try:
            found.add(rules().resolve(each))
        except LocationError:
            # Not in a folder that may be read, so not in the table's folder either.
            foreign += 1
    return found, foreign


def is_there(folder: Folder, location: str) -> bool:
    """Tell whether a file that some metadata names is in the folder."""
    try:
        return rules().resolve(location) in folder.files
    except LocationError:
        return False


def other_metadata(table: Table, folder: Folder) -> list[str]:
    """Return the metadata files in the table's folder that the table itself doesn't name.

    Raises:
        NotCertainError: Another table is in the same folder.
    """
    named, _ = _resolved(
        [table.metadata_location, *(each.metadata_file for each in table.metadata.metadata_log)]
    )
    own_folder = rules().resolve(table.metadata_location).rpartition("/")[0]
    found = []
    for path in folder.files:
        parent, _, name = path.rpartition("/")
        is_metadata = _METADATA_FILE.fullmatch(name) is not None
        if "/_delta_log/" in path or (is_metadata and parent != own_folder):
            raise NotCertainError("Another table is in the same folder, and could use the files")
        if is_metadata and path not in named:
            found.append(path)
    return found


def read_metadata(table: Table, path: str) -> TableMetadata:
    """Read another metadata file with the access that the table has."""
    return FromInputFile.table_metadata(table.io.new_input(path))


def other_snapshots(
    table: Table, others: Sequence[TableMetadata], folder: Folder
) -> tuple[list[Snapshot], list[str]]:
    """Return the snapshots that only other metadata files have, and the statistics they name.

    A metadata file can fall off the end of the table's log, and is just history then. A newer one
    isn't history. It is from a write that failed, or from a copy of the table that lives on, so
    what it names counts as used.

    Raises:
        NotCertainError: One of the files is from another table.
    """
    if any(each.table_uuid != table.metadata.table_uuid for each in others):
        raise NotCertainError(
            "The folder also has metadata of another table, which could use the files. This "
            "happens when a table was dropped and created again in the same place"
        )
    log = [each.timestamp_ms for each in table.metadata.metadata_log]
    oldest = min([table.metadata.last_updated_ms, *log])
    known = {each.snapshot_id for each in table.metadata.snapshots}
    newer = [each for each in others if each.last_updated_ms >= oldest]
    snapshots = {
        snapshot.snapshot_id: snapshot
        for each in newer
        for snapshot in each.snapshots
        if snapshot.snapshot_id not in known
        # Without its list it can't be read by anyone.
        and is_there(folder, snapshot.manifest_list)
    }
    return list(snapshots.values()), [path for each in newer for path in statistics_of(each)]


def statistics_of(metadata: TableMetadata) -> list[str]:
    """Return the statistics files that a metadata file names."""
    return [
        each.statistics_path
        for files in (metadata.statistics, metadata.partition_statistics)
        for each in files
    ]


def _is_judged(path: str, folder: Folder, partitions: Collection[str]) -> bool:
    """Tell whether a file is of a kind that this looks for.

    Iceberg leaves the same ones alone: hidden files, and those that lead to the table's history.
    """
    *parents, name = path.removeprefix(folder.location + "/").split("/")
    hidden = any(
        part.startswith((".", "_")) and part.partition("=")[0] not in partitions for part in parents
    ) or name.startswith((".", "_"))
    return not hidden and name != "version-hint.text" and not _METADATA_FILE.fullmatch(name)


def compare(
    folder: Folder,
    used: Collection[str],
    partitions: Collection[str],
    now: datetime,
    wait: timedelta = WAIT,
) -> Comparison:
    """Compare what is in a folder with everything that the table names.

    Args:
        folder: The table's folder.
        used: Every file that the table names.
        partitions: The names of its partition fields. Their folders are never hidden.
        now: The time.
        wait: How old a file must be to be judged.

    Raises:
        NotCertainError: The table seems to name the same files in another way.
    """
    named, foreign = _resolved(used)
    unnamed = [
        file
        for path, file in folder.files.items()
        if path not in named and _is_judged(path, folder, partitions)
    ]
    # A bucket can have a second name, for example. Then every file would look unused.
    not_there = {path.rpartition("/")[2] for path in named if path not in folder.files}
    if any(each.path.rpartition("/")[2] in not_there for each in unnamed):
        raise NotCertainError(
            "The table names files that are not where it says, and files with the same names are "
            "in its folder. They may be the same ones"
        )
    unused = [each for each in unnamed if now - each.written_at >= wait]
    return Comparison(
        unused=sorted(unused, key=lambda each: (-each.bytes, each.path)),
        recent=len(unnamed) - len(unused),
        elsewhere=foreign + sum(not path.startswith(folder.location + "/") for path in named),
    )
