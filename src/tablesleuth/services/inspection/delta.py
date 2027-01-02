"""Reads the history and files of a Delta table through delta-rs."""

import base64
import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final

import pyarrow as pa
from deltalake import DeltaTable

from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.inspection.column_searches import ColumnSearches, find_searches
from tablesleuth.services.inspection.delta_columns import read_columns
from tablesleuth.services.inspection.facts import (
    Details,
    SnapshotFacts,
    Totals,
    VersionFacts,
    without_secrets,
)
from tablesleuth.services.tables import OpenDelta, count_delta, read_commit

# The last characters of a deletion vector's name are the id of its file.
_ID_LENGTH: Final = 20
_LISTED: Final = {"path", "partition", "num_records", "size_bytes", "deletion_vector"}
# What is kept of a commit's own description. The rest can hold table properties, conditions with
# data in them, or anything a user wrote.
_KEPT: Final = {
    "clientVersion",
    "engineInfo",
    "inCommitTimestamp",
    "isBlindAppend",
    "isolationLevel",
    "operation",
    "operationMetrics",
    "readVersion",
    "timestamp",
}


def _time(info: dict[str, Any], written_at: datetime) -> datetime:
    found = info.get("inCommitTimestamp") or info.get("timestamp")
    return datetime.fromtimestamp(found / 1000, UTC) if isinstance(found, int) else written_at


def _z_order(info: dict[str, Any]) -> dict[str, list[str]]:
    """Return the columns that a version put its files in order by, if any."""
    text = (info.get("operationParameters") or {}).get("zOrderBy")
    try:
        # Spark writes the list as text.
        columns = json.loads(text) if isinstance(text, str) else text
    except ValueError:
        return {}
    found = [str(each) for each in columns] if isinstance(columns, list) else []
    return {"zOrderBy": found} if found else {}


def read_version(delta: OpenDelta, version: int) -> SnapshotFacts:
    """Return what the log says about a version, without its totals."""
    info = read_commit(delta.log, version)
    operation = info.get("operation")
    return SnapshotFacts(
        snapshot_id=str(version),
        parent_id=str(version - 1) if version else None,
        committed_at=_time(info, delta.log.commits[version].written_at),
        operation=str(operation) if operation else None,
        schema_id=None,
        totals="not_read" if version in delta.log.readable else "unavailable",
        summary={name: value for name, value in info.items() if name in _KEPT} | _z_order(info),
    )


def read_details(table: DeltaTable) -> Details:
    """Return the properties and layout of the version that was opened."""
    metadata = table.metadata()
    return Details(
        schema_id=None,
        refs=[],
        properties=without_secrets(metadata.configuration),
        partitioned_by=list(metadata.partition_columns),
        sorted_by=[],
    )


def _fields(table: DeltaTable) -> list[dict[str, Any]]:
    return list(json.loads(table.schema().to_json())["fields"])


def read_current(delta: OpenDelta) -> tuple[datetime | None, list[dict[str, Any]]]:
    """Return when the opened version was written, if the log still says, and its columns."""
    version = delta.table.version()
    known = version in delta.log.commits
    return read_version(delta, version).committed_at if known else None, _fields(delta.table)


class VersionReader:
    """Reads the totals of versions. Going up one by one is far cheaper than opening each."""

    def __init__(self, delta: OpenDelta) -> None:
        """Create a reader that has not opened anything."""
        self._delta = delta
        self._table: DeltaTable | None = None

    def read(self, version: int) -> VersionFacts:
        """Return the totals and schema of a version that the log says is readable."""
        table = self._table
        if table is None or table.version() != version - 1:
            table = self._delta.at(version)
        else:
            table.load_as_version(version)
        self._table = table
        count = count_delta(pa.table(table.get_add_actions()))
        return VersionFacts(
            Totals(
                data_files=count.files,
                delete_files=count.deletion_vectors,
                bytes=count.bytes,
                stored_rows=count.stored_rows,
                rows=count.rows,
            ),
            _fields(table),
        )


def vector_path(vector: dict[str, Any]) -> str | None:
    """Return the file with a deletion vector, or None when the log itself holds it."""
    name = str(vector["pathOrInlineDv"])
    if vector["storageType"] == "i":
        return None
    if vector["storageType"] == "p":
        return name
    folder, encoded = name[:-_ID_LENGTH], name[-_ID_LENGTH:]
    file = f"deletion_vector_{uuid.UUID(bytes=base64.z85decode(encoded))}.bin"
    return f"{folder}/{file}" if folder else file


def _inline_id(vector: dict[str, Any]) -> str | None:
    """Return text that stands for a deletion vector that the log itself holds."""
    if vector["storageType"] != "i":
        return None
    return hashlib.sha256(str(vector["pathOrInlineDv"]).encode()).hexdigest()


def read_files(
    delta: OpenDelta, version: int
) -> tuple[list[dict[str, Any]], Callable[[], ColumnSearches]]:
    """Return the files of a version, and a function that says what searches have to open.

    The files are rows of ``facts.FILES``. The function needs no storage, and can take a while.

    Raises:
        NotFoundError: The log doesn't go back that far any more.
    """
    if version not in delta.log.readable:
        raise NotFoundError("The table's log no longer has what it takes to read this version")
    table = delta.table
    if version != table.version():
        table = delta.at(version)
    actions = pa.table(table.get_add_actions())
    columns, left_out = read_columns(actions, _fields(table))
    sizes = actions["size_bytes"].to_pylist()
    # Without the limits of every column, which take most of the memory in a large table.
    actions = actions.select([name for name in actions.column_names if name in _LISTED])
    found = []
    for file in actions.to_pylist():
        partition = {
            name: None if value is None else str(value)
            for name, value in (file.get("partition") or {}).items()
        }
        shared = {"partition": partition, "spec_id": None}
        found.append(
            {
                "content": "data",
                "path": file["path"],
                "inline_id": None,
                "applies_to": None,
                "format": "PARQUET",
                "rows": file.get("num_records"),
                "bytes": file["size_bytes"],
                **shared,
            }
        )
        if vector := file.get("deletion_vector"):
            found.append(
                {
                    "content": "deletion vector",
                    "path": vector_path(vector),
                    "inline_id": _inline_id(vector),
                    "applies_to": file["path"],
                    "format": None,
                    "rows": vector["cardinality"],
                    "bytes": vector["sizeInBytes"],
                    **shared,
                }
            )
    return found, lambda: find_searches(columns, sizes, [0] * len(sizes), left_out)
