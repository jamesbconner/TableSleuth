"""Finds out from a Delta table's log folder which versions can be read, and what made them.

This looks at the log itself, because delta-rs 1.7.0 gets two cases wrong without an error:

- When the start of the log is gone and there is no checkpoint, it returns a version with only the
  files that the remaining commits added.
- When a commit has no information about itself, its history gives the older ones wrong versions.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from pyarrow.fs import FileSelector, FileSystem

_COMMIT: Final = re.compile(r"(\d{20})\.json")
# In one file, in numbered parts, or in the v2 form with a unique name.
_CHECKPOINT: Final = re.compile(
    r"(\d{20})\.checkpoint(?:\.(\d{10})\.(\d{10})|\.[0-9a-f-]{36})?\.(?:parquet|json)"
)


@dataclass(frozen=True)
class Commit:
    """One commit file."""

    path: str
    written_at: datetime


@dataclass(frozen=True)
class DeltaLog:
    """The log folder of a table, as it was when the table was opened."""

    filesystem: FileSystem
    commits: dict[int, Commit]
    # Versions whose list of files can be put together from what is left of the log.
    readable: frozenset[int]


def _whole_checkpoints(names: list[str]) -> set[int]:
    whole, parts = set(), Counter[tuple[int, int]]()
    for name in names:
        if match := _CHECKPOINT.fullmatch(name):
            if match[3]:
                parts[int(match[1]), int(match[3])] += 1
            else:
                whole.add(int(match[1]))
    return whole | {version for (version, total), found in parts.items() if found == total}


def read_log(filesystem: FileSystem, folder: str, current: int) -> DeltaLog:
    """List a table's log, up to the version that was opened."""
    files = filesystem.get_file_info(FileSelector(f"{folder}/_delta_log"))
    commits = {
        int(match[1]): Commit(file.path, file.mtime)
        for file in files
        if (match := _COMMIT.fullmatch(file.base_name)) and int(match[1]) <= current
    }
    checkpoints = _whole_checkpoints([file.base_name for file in files])
    readable: set[int] = set()
    for version in sorted(commits.keys() | checkpoints):
        # A version needs a checkpoint, or the version before it and its own commit.
        follows = version == 0 or version - 1 in readable
        if version in checkpoints or (version in commits and follows):
            readable.add(version)
    return DeltaLog(filesystem, commits, frozenset(readable))


def read_commit(log: DeltaLog, version: int) -> dict[str, Any]:
    """Return what a commit says about itself, or nothing if it doesn't."""
    with log.filesystem.open_input_stream(log.commits[version].path) as stream:
        # Usually the first line. The others can be a line for each of very many files.
        for line in stream.read().splitlines():
            if b'"commitInfo"' in line and (info := json.loads(line).get("commitInfo")):
                return dict(info)
    return {}
