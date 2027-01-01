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

import pyarrow.compute as pc
import pyarrow.parquet as pq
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
    # The table's, with the log in it.
    folder: str
    commits: dict[int, Commit]
    # Versions whose list of files can be put together from what is left of the log.
    readable: frozenset[int]
    # The files of every whole checkpoint.
    checkpoints: dict[int, tuple[str, ...]]
    # The files of the newest whole checkpoint up to this version, and its number.
    checkpoint: tuple[str, ...]
    checkpoint_version: int | None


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
    newest = max((version for version in checkpoints if version <= current), default=None)
    paths: dict[int, tuple[str, ...]] = dict.fromkeys(checkpoints, ())
    for file in files:
        if (match := _CHECKPOINT.fullmatch(file.base_name)) and int(match[1]) in paths:
            paths[int(match[1])] += (file.path,)
    ours = () if newest is None else paths[newest]
    return DeltaLog(filesystem, folder, commits, frozenset(readable), paths, ours, newest)


def read_commit(log: DeltaLog, version: int) -> dict[str, Any]:
    """Return what a commit says about itself, or nothing if it doesn't."""
    with log.filesystem.open_input_stream(log.commits[version].path) as stream:
        # Usually the first line. The others can be a line for each of very many files.
        for line in stream.read().splitlines():
            if b'"commitInfo"' in line and (info := json.loads(line).get("commitInfo")):
                return dict(info)
    return {}


def whole_log(log: DeltaLog) -> list[str]:
    """Return the files of the log that together name every file of every version in it.

    Of the checkpoints, those are enough that no earlier version leads to. The others only repeat
    what the commits say.
    """
    starts = [
        version
        for version in sorted(log.checkpoints)
        if version not in log.commits or (version and version - 1 not in log.readable)
    ]
    checkpoints = [path for version in starts for path in log.checkpoints[version]]
    return [*checkpoints, *(each.path for each in log.commits.values())]


def commits_since_checkpoint(log: DeltaLog) -> list[int]:
    """Return the versions that opening the table reads one by one, newest first."""
    last = -1 if log.checkpoint_version is None else log.checkpoint_version
    return sorted((version for version in log.commits if version > last), reverse=True)


def _clustering_in(actions: list[dict[str, Any]]) -> list[list[str]] | None:
    """Return the columns that some actions cluster by, or None if they don't say."""
    for action in reversed(actions):
        domain = action.get("domainMetadata") or {}
        if domain.get("domain") == "delta.clustering":
            if domain.get("removed"):
                return []
            columns = json.loads(domain["configuration"]).get("clusteringColumns", [])
            return [[str(part) for part in column] for column in columns]
    return None


def _checkpoint_actions(log: DeltaLog, path: str) -> list[dict[str, Any]]:
    """Return the actions with metadata of a checkpoint, without its long list of files."""
    if path.endswith(".json"):
        with log.filesystem.open_input_stream(path) as stream:
            lines = stream.read().splitlines()
        return [json.loads(line) for line in lines if b'"domainMetadata"' in line]
    with log.filesystem.open_input_file(path) as file:
        parquet = pq.ParquetFile(file)
        if "domainMetadata" not in parquet.schema_arrow.names:
            return []
        rows = parquet.read(columns=["domainMetadata"])
        return list(rows.filter(pc.is_valid(rows["domainMetadata"])).to_pylist())


def read_clustering(log: DeltaLog) -> list[list[str]]:
    """Return the columns that a table is clustered by, each as its path of names in the log.

    delta-rs doesn't tell.
    """
    for version in commits_since_checkpoint(log):
        with log.filesystem.open_input_stream(log.commits[version].path) as stream:
            lines = [each for each in stream.read().splitlines() if b'"domainMetadata"' in each]
        found = _clustering_in([json.loads(line) for line in lines])
        if found is not None:
            return found
    actions = [each for path in log.checkpoint for each in _checkpoint_actions(log, path)]
    return _clustering_in(actions) or []
