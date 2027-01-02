"""Reads what a Delta log says about the columns of each data file."""

from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Any, Final

import pyarrow as pa
import pyarrow.compute as pc

from tablesleuth.services.inspection.column_searches import MOST_VALUES, ColumnFiles

PHYSICAL_NAME: Final = "delta.columnMapping.physicalName"
_NOT_SEARCHED: Final = {"variant", "void"}
# Spark never writes limits for these.
_WITHOUT_LIMITS: Final = {"binary", "boolean"}

type _Path = tuple[str, ...]


def struct_part(files: pa.Table, kind: str, column: Sequence[str]) -> pa.ChunkedArray | None:
    """Return one column of what the log says, such as the smallest values, or None."""
    if kind not in files.column_names:
        return None
    found = files[kind]
    for name in column:
        if not pa.types.is_struct(found.type) or found.type.get_field_index(name) < 0:
            return None
        found = pc.struct_field(found, name)
    return found


def _leaves(
    fields: list[dict[str, Any]], path: str = "", physical: _Path = ()
) -> Iterator[tuple[ColumnFiles, _Path, Any]]:
    """Find the columns with values of their own, by the names that users and the log know."""
    for field in fields:
        metadata, kind = field.get("metadata") or {}, field["type"]
        number = metadata.get("delta.columnMapping.id")
        name = f"{path}{field['name']}"
        names = (*physical, str(metadata.get(PHYSICAL_NAME, field["name"])))
        if isinstance(kind, dict) and "fields" in kind:
            yield from _leaves(kind["fields"], f"{name}.", names)
        else:
            yield ColumnFiles(number if isinstance(number, int) else None, name), names, kind


def _with_limits(files: pa.Table, column: ColumnFiles, names: _Path) -> ColumnFiles:
    count = files.num_rows
    nothing = pa.chunked_array([pa.nulls(count, pa.int64())])
    partition = struct_part(files, "partition", [column.path])
    if partition is not None:
        # The log has the value instead of limits, and the file doesn't have the column.
        return replace(
            column,
            low=nothing,
            high=nothing,
            empty=pc.is_null(partition).to_pylist(),
            parts=[str(value) for value in partition.to_pylist()],
        )
    low, high = (struct_part(files, kind, names) for kind in ("min", "max"))
    nulls = struct_part(files, "null_count", names)
    if low is None or high is None or low.type != high.type or pa.types.is_null(low.type):
        low = high = nothing
    empty = [False] * count
    if nulls is not None:
        empty = pc.fill_null(pc.equal(nulls, files["num_records"]), fill_value=False).to_pylist()
    return replace(column, low=low, high=high, empty=empty)


def read_columns(files: pa.Table, fields: list[dict[str, Any]]) -> tuple[list[ColumnFiles], int]:
    """Return what the log says about each column, and how many were too many to look at.

    Args:
        files: What delta-rs returns for the files of a version.
        fields: The columns of that version.
    """
    room = MOST_VALUES // max(files.num_rows, 1)
    found, left_out = [], 0
    for column, names, kind in _leaves(fields):
        if not isinstance(kind, str) or kind in _NOT_SEARCHED:
            found.append(column)
        elif room:
            room -= 1
            column = replace(column, has_limits=kind not in _WITHOUT_LIMITS)
            found.append(_with_limits(files, column, names))
        else:
            left_out += 1
            found.append(column)
    return found, left_out
