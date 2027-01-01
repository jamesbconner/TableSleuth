"""Finds the Iceberg and Delta tables in a folder, and in all folders in it."""

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Final

from pyarrow.fs import FileSelector, FileSystem, FileType

from tablesleuth.schemas.tables import TableFormat
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.connections.run import call
from tablesleuth.services.storage import ReadOnlyFileIO, rules
from tablesleuth.services.storage.folders import actual_folder, descend, is_hidden
from tablesleuth.services.tables.open import is_metadata_file

TABLES_SHOWN: Final = 1000
SECONDS: Final = 15.0

# Returns the names in a folder, and whether each is a folder itself.
Names = Callable[[str], Iterator[tuple[str, bool]]]


@dataclass(frozen=True)
class FoundTable:
    """A table's folder, with its path from the folder that was searched. Empty for that one."""

    name: str
    place: str
    format: TableFormat


@dataclass
class FoundTables:
    """What a search found. It stops when there are too many tables or when it takes too long."""

    tables: list[FoundTable] = field(default_factory=list)
    complete: bool = True
    _until: float = field(default_factory=lambda: time.monotonic() + SECONDS)

    def must_stop(self) -> bool:
        """Tell whether the search has to end here, before it is complete."""
        if len(self.tables) > TABLES_SHOWN or time.monotonic() > self._until:
            self.complete = False
        return not self.complete

    def finish(self) -> FoundTables:
        """Keep as many tables as are shown, by name."""
        self.complete = self.complete and len(self.tables) <= TABLES_SHOWN
        self.tables = sorted(self.tables[:TABLES_SHOWN], key=lambda each: each.name)
        return self


@dataclass(frozen=True)
class _Folder:
    path: str
    format: TableFormat | None
    # None of a table's own folders, which can be very many.
    inner: list[str]


def _look(path: str, names: Names) -> _Folder:
    """Tell whether a folder is a table, by the same signs as ``open.find_format``."""
    inner = []
    for name, is_folder in names(path):
        if name == "_delta_log" and is_folder:
            return _Folder(path, "delta", [])
        if is_folder:
            inner.append(name)
    # Other things can have a folder with this name too.
    if "metadata" in inner and any(
        is_metadata_file(name) for name, is_folder in names(f"{path}/metadata") if not is_folder
    ):
        return _Folder(path, "iceberg", [])
    return _Folder(path, None, [f"{path}/{name}" for name in inner if not is_hidden(name)])


def _names_in(filesystem: FileSystem) -> Names:
    def names(path: str) -> Iterator[tuple[str, bool]]:
        for each in filesystem.get_file_info(FileSelector(path)):
            yield each.base_name, each.type == FileType.Directory

    return names


def _names_on_s3(client: Any, must_stop: Callable[[], bool]) -> Names:
    """Page by page, because a folder can have very many files, and often the first ones tell."""

    def names(path: str) -> Iterator[tuple[str, bool]]:
        bucket, _, folder = path.partition("/")
        top = f"{folder}/" if folder else ""
        pages = client.get_paginator("list_objects_v2")
        for page in pages.paginate(Bucket=bucket, Prefix=top, Delimiter="/"):
            for each in page.get("CommonPrefixes", []):
                # Without a name when two slashes follow each other.
                if name := each["Prefix"].removeprefix(top).rstrip("/"):
                    yield name, True
            for each in page.get("Contents", []):
                yield each["Key"].removeprefix(top), False
            if page["IsTruncated"] and must_stop():
                return

    return names


def _search(path: str) -> FoundTables:
    location = rules().resolve(path).rstrip("/")
    on_s3 = location.startswith("s3://")
    place = location.removeprefix("s3://")
    bucket = place.split("/")[0]
    io = ReadOnlyFileIO()
    filesystem = io.fs_by_scheme("s3" if on_s3 else "file", bucket if on_s3 else "")
    if filesystem.get_file_info(place).type != FileType.Directory:
        raise NotFoundError("There is no folder at this path")

    found = FoundTables()
    client = io.s3_client(bucket) if on_s3 else None
    names = _names_in(filesystem) if client is None else _names_on_s3(client, found.must_stop)

    def take(folder: _Folder) -> list[str]:
        if folder.format is not None:
            name = folder.path.removeprefix(place).lstrip("/")
            actual = f"s3://{folder.path}" if on_s3 else actual_folder(folder.path)
            # None when it was moved out of reach a moment ago.
            if actual is not None:
                found.tables.append(FoundTable(name, actual, folder.format))
        return folder.inner

    descend(
        [place],
        lambda each: _look(each, names),
        take,
        # There are no links on S3.
        str if on_s3 else actual_folder,
        found.must_stop,
    )
    return found.finish()


async def find_tables(path: str) -> FoundTables:
    """Find the tables in a folder and in all folders in it. Nothing in a table is looked at.

    Args:
        path: On S3 or in the local tables folder.

    Raises:
        ConnectionFailedError: It can't be read, or may not be.
        NotFoundError: There is no folder.
    """
    return await call("Search for tables", lambda: _search(path))
