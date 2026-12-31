"""Reads what tells whether a Delta table needs maintenance."""

import json
from collections.abc import Iterable, Sequence
from typing import Any, Final
from urllib.parse import unquote

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable
from pyarrow.fs import FileSelector

from tablesleuth.db import Snapshot
from tablesleuth.services.findings import Layout, Unused
from tablesleuth.services.tables import OpenDelta, read_clustering

_PHYSICAL_NAME: Final = "delta.columnMapping.physicalName"


def find_unused(delta: OpenDelta) -> Unused:
    """Find the files that VACUUM would delete. This only looks, and deletes nothing.

    delta-rs goes by the log, and still names files that were deleted long ago. So this also looks
    at what is there, which gives their sizes too.
    """
    listed = delta.table.vacuum(dry_run=True)
    if not listed:
        return Unused(0, 0)
    # Some names are encoded once more in the log than in storage.
    names = {name for path in listed for name in (path, unquote(path))}
    filesystem = delta.log.filesystem
    folder = filesystem.normalize_path(delta.log.folder).rstrip("/") + "/"
    there = filesystem.get_file_info(FileSelector(folder, recursive=True))
    sizes = [each.size or 0 for each in there if each.path.removeprefix(folder) in names]
    return Unused(len(sizes), sum(sizes))


def _physical(table: DeltaTable, column: Sequence[str]) -> tuple[str, ...]:
    """Return the names that statistics use for a column, which differ after a rename."""
    fields = json.loads(table.schema().to_json())["fields"]
    found = []
    for name in column:
        field = next((each for each in fields if each["name"] == name), None)
        if field is None:
            return tuple(column)
        found.append(str(field["metadata"].get(_PHYSICAL_NAME, name)))
        inner = field["type"]
        fields = inner.get("fields", []) if isinstance(inner, dict) else []
    return tuple(found)


def _logical(table: DeltaTable, column: Sequence[str]) -> str:
    """Return the name that users know, for a column by the name in the log."""
    fields = json.loads(table.schema().to_json())["fields"]
    found = []
    for name in column:
        field = next(
            (each for each in fields if each["metadata"].get(_PHYSICAL_NAME, each["name"]) == name),
            None,
        )
        if field is None:
            return ".".join(column)
        found.append(str(field["name"]))
        inner = field["type"]
        fields = inner.get("fields", []) if isinstance(inner, dict) else []
    return ".".join(found)


def _last_z_order(snapshots: Iterable[Snapshot]) -> list[str]:
    """Return the columns of the newest OPTIMIZE that had any."""
    for each in sorted(snapshots, key=lambda each: int(each.snapshot_id), reverse=True):
        if columns := each.summary.get("zOrderBy"):
            return [str(column) for column in columns]
    return []


def _limits(files: pa.Table, kind: str, column: Sequence[str]) -> list[Any]:
    """Return a column's lowest or highest value in each file, or None where it isn't known."""
    if kind not in files.column_names:
        return [None] * files.num_rows
    found = files[kind]
    for name in column:
        if not pa.types.is_struct(found.type) or found.type.get_field_index(name) < 0:
            return [None] * files.num_rows
        found = pc.struct_field(found, name)
    return list(found.to_pylist())


def read_layout(delta: OpenDelta, snapshots: Iterable[Snapshot]) -> Layout | None:
    """Return the order that a table's files should have, and what range each file covers.

    Returns:
        None when the table has no clustering, and no Z-order that its log still knows of.
    """
    table = delta.table
    clustered = "clustering" in (table.protocol().writer_features or [])
    columns = read_clustering(delta.log) if clustered else []
    if columns:
        names = {_logical(table, each): tuple(each) for each in columns}
    else:
        names = {each: _physical(table, each.split(".")) for each in _last_z_order(snapshots)}
    if not names:
        return None
    # Not flattened, because delta-rs can't do that when only some files have a deletion vector.
    files = pa.table(table.get_add_actions())
    partitioned = "partition" in files.column_names
    partitions = files["partition"].to_pylist() if partitioned else [None] * files.num_rows
    return Layout(
        clustered=bool(columns),
        columns=list(names),
        partitions=[str(each or "") for each in partitions],
        bytes=files["size_bytes"].to_pylist(),
        ranges={
            name: list(
                zip(_limits(files, "min", column), _limits(files, "max", column), strict=True)
            )
            for name, column in names.items()
        },
    )
