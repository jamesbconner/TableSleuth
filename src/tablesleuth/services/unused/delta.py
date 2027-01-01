"""Tells what a Delta table's log still names, which is what ``find`` compares its folder with.

Files of old versions are named too, until the log forgets them. So they are never called unused
here. VACUUM deletes them as well, which the finding about unused files counts.
"""

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Final
from urllib.parse import unquote

import pyarrow.parquet as pq
from pyarrow.fs import FileSystem

from tablesleuth.services.inspection import vector_path
from tablesleuth.services.unused import find

# Hidden folders are left alone, but this one has files of the table.
CHANGE_DATA: Final = "_change_data"

# Delta's own default, after which VACUUM deletes files that no version names.
_RETENTION: Final = "interval 1 week"
_INTERVAL: Final = re.compile(r"\s*(?:interval\s+)?((?:\d+\s+[a-z]+\s*)+)", re.IGNORECASE)
_PART: Final = re.compile(r"(\d+)\s+(week|day|hour|minute|second|millisecond|microsecond)s?")
# An address, or a drive. Inside a relative name, the log encodes a colon.
_ABSOLUTE: Final = re.compile(r"/|[a-z][a-z0-9+.-]*:", re.IGNORECASE)


@dataclass(frozen=True)
class Named:
    """What one file of the log names."""

    # As the log has them.
    files: set[str] = field(default_factory=set)
    # More files of the log, which a checkpoint leaves a part of its list to.
    sidecars: list[str] = field(default_factory=list)


def waiting_time(properties: Mapping[str, str]) -> timedelta:
    """Return how old a file must be before it is judged. VACUUM waits as long or shorter.

    Raises:
        NotCertainError: The table's own setting can't be understood.
    """
    text = properties.get("delta.deletedFileRetentionDuration", _RETENTION)
    whole = _INTERVAL.fullmatch(text)
    parts = _PART.findall(whole[1].lower()) if whole else []
    if whole is None or len(parts) != len(whole[1].split()) // 2:
        raise find.NotCertainError(
            "The table's property delta.deletedFileRetentionDuration can't be understood"
        )
    try:
        kept = sum((timedelta(**{f"{unit}s": int(many)}) for many, unit in parts), timedelta())
    except OverflowError:
        kept = timedelta.max
    return max(kept, find.WAIT)


def check_alone(folder: find.Folder) -> None:
    """Refuse a folder in which another table could use the files.

    Raises:
        NotCertainError: There is one.
    """
    log = f"{folder.location}/_delta_log/"
    if any("/_delta_log/" in path and not path.startswith(log) for path in folder.files):
        raise find.NotCertainError("Another table is in the same folder, and could use the files")
    if any(path.endswith((".metadata.json", ".metadata.json.gz")) for path in folder.files):
        raise find.NotCertainError(
            "The folder also has the metadata of an Iceberg table, which could use the files"
        )


def _rows(filesystem: FileSystem, path: str) -> Iterator[dict[str, Any]]:
    """Return what a file of the log says, without the limits of columns where possible."""
    if path.endswith(".json"):
        with filesystem.open_input_stream(path) as stream:
            yield from (json.loads(line) for line in stream.read().splitlines() if line.strip())
        return
    with filesystem.open_input_file(path) as file:
        parquet = pq.ParquetFile(file)
        wanted = {
            "add": ["path", "deletionVector"],
            "remove": ["path", "deletionVector"],
            "sidecar": ["path"],
        }
        there = set(parquet.schema_arrow.names) & set(wanted)
        columns = [f"{kind}.{name}" for kind in there for name in wanted[kind]]
        for batch in parquet.iter_batches(columns=columns):
            yield from batch.to_pylist()


def read_named(filesystem: FileSystem, folder: str, path: str) -> Named:
    """Read which files a commit, a checkpoint or a sidecar names.

    Args:
        filesystem: Where the table is.
        folder: The table's folder there.
        path: The file to read.
    """
    found = Named()
    for row in _rows(filesystem, path):
        # Also the removed ones, because older versions have them.
        for action in filter(None, (row.get(kind) for kind in ("add", "remove", "cdc"))):
            if name := action.get("path"):
                found.files.add(name)
            vector = action.get("deletionVector") or {}
            if vector.get("storageType") and (name := vector_path(vector)):
                found.files.add(name)
        if name := (row.get("sidecar") or {}).get("path"):
            # They are always in this folder, whether or not the whole address is given.
            file = unquote(name).rpartition("/")[2]
            found.sidecars.append(f"{folder}/_delta_log/_sidecars/{file}")
    return found


def locations(folder: find.Folder, names: Iterable[str]) -> set[str]:
    """Return where the files are that the log names.

    The log encodes them like an address. Some writers don't, so a file that is there by the name
    as it is written counts too.
    """
    found = set()
    for name in names:
        start = "" if _ABSOLUTE.match(name) else f"{folder.location}/"
        found.add(start + unquote(name))
        if find.is_there(folder, start + name):
            found.add(start + name)
    return found
