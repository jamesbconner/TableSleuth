"""Finds the Parquet files in a folder, and in all folders in it."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched
from typing import Any, Final

from pyarrow.fs import FileInfo, FileSelector, FileSystem, FileType

from tablesleuth.schemas.tables import TableFormat

FILES_SHOWN: Final = 1000
SECONDS: Final = 15.0
FOLDERS_AT_ONCE: Final = 16
ENDINGS: Final = (".parquet", ".parq", ".pq")


@dataclass(frozen=True)
class Below:
    """A file, with its path from the folder that was searched."""

    name: str
    bytes: int
    changed_at: datetime | None


@dataclass
class Found:
    """What a search found. It stops when there are too many files or when it takes too long."""

    table: TableFormat | None = None
    files: list[Below] = field(default_factory=list)
    others: int = 0
    complete: bool = True
    _until: float = field(default_factory=lambda: time.monotonic() + SECONDS)

    def add(self, file: Below) -> None:
        """Keep a file if its name is that of a Parquet file."""
        if file.name.lower().endswith(ENDINGS):
            self.files.append(file)
        else:
            self.others += 1

    def must_stop(self) -> bool:
        """Tell whether the search has to end here, before it is complete."""
        if len(self.files) > FILES_SHOWN or time.monotonic() > self._until:
            self.complete = False
        return not self.complete

    def finish(self) -> Found:
        """Keep as many files as are shown, by name."""
        self.complete = self.complete and len(self.files) <= FILES_SHOWN
        self.files = sorted(self.files[:FILES_SHOWN], key=lambda each: each.name)
        return self


def is_hidden(name: str) -> bool:
    """Tell whether engines leave this out too.

    Such names are for logs, marks and files that are being written.
    """
    return name.startswith(("_", "."))


def table_in(folders: set[str]) -> TableFormat | None:
    """Return of which kind of table this is the folder, going by the folders in it."""
    if "_delta_log" in folders:
        return "delta"
    return "iceberg" if "metadata" in folders else None


def _folders_in(listed: list[FileInfo], top: str, found: Found) -> list[str]:
    """Keep the files of one folder, and return the folders in it."""
    folders = []
    for info in sorted(listed, key=lambda each: str(each.path)):
        if is_hidden(info.base_name):
            continue
        if info.type == FileType.Directory:
            folders.append(info.path)
        else:
            name = info.path.removeprefix(top).lstrip("/")
            found.add(Below(name, info.size, info.mtime))
    return folders


def walk(filesystem: FileSystem, top: str, actual: Callable[[str], str | None]) -> Found:
    """Search folder by folder, those that are less deep first.

    Args:
        filesystem: Where the folder is.
        top: The folder.
        actual: Returns what a folder really is, or nothing if it may not be read. A link can lead
            to a folder above it, or out of the allowed ones.
    """

    def look(path: str) -> list[FileInfo]:
        listed: list[FileInfo] = filesystem.get_file_info(FileSelector(path))
        return listed

    first = look(top)
    folders = {each.base_name for each in first if each.type == FileType.Directory}
    found, seen = Found(table=table_in(folders)), {None, top}
    level = _folders_in(first, top, found)
    with ThreadPoolExecutor(FOLDERS_AT_ONCE, thread_name_prefix="parquet") as threads:
        while level:
            deeper: list[str] = []
            # A dictionary, because two links can lead to the same folder.
            new = {place: each for each in level if (place := actual(each)) not in seen}
            seen.update(new)
            for some in batched(new.values(), FOLDERS_AT_ONCE, strict=False):
                if found.must_stop():
                    return found.finish()
                for listed in threads.map(look, some):
                    deeper += _folders_in(listed, top, found)
            level = deeper
    return found.finish()


def sweep(client: Any, bucket: str, folder: str) -> Found:
    """Search a folder on S3 in one go, by name.

    S3 has no folders, only names. So this takes a request for each 1,000 files, where going from
    folder to folder takes one for each folder, and partitioned data can have thousands.
    """
    top = f"{folder}/" if folder else ""

    def has(name: str) -> bool:
        answer = client.list_objects_v2(Bucket=bucket, Prefix=f"{top}{name}/", MaxKeys=1)
        return bool(answer["KeyCount"])

    found = Found(table=table_in({name for name in ("_delta_log", "metadata") if has(name)}))
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=top)
    for page in pages:
        for each in page.get("Contents", []):
            name = each["Key"].removeprefix(top)
            # Some tools make empty files that stand for folders.
            if name.endswith("/") or not name or any(map(is_hidden, name.split("/"))):
                continue
            found.add(Below(name, each["Size"], each["LastModified"]))
        if page["IsTruncated"] and found.must_stop():
            break
    return found.finish()
