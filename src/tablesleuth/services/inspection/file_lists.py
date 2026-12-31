"""Searches, sorts and pages through the stored list of a snapshot's files."""

import io
import re
from dataclasses import dataclass
from functools import reduce
from typing import Any, Final, Literal
from urllib.parse import unquote

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from tablesleuth.services.inspection.facts import FILES

SortColumn = Literal["path", "partition", "rows", "bytes"]

_FULL: Final = re.compile(r"/|[a-z][a-z0-9+.-]*:/", re.IGNORECASE)

# The partition as text, such as "day=2026-01-31/area is empty".
_LABEL: Final = "partition_label"


@dataclass(frozen=True)
class FileQuery:
    """Which files to return. Everything that is left out doesn't restrict the list."""

    content: str | None = None
    partition: str | None = None
    search: str | None = None
    min_bytes: int | None = None
    max_bytes: int | None = None
    sort: SortColumn = "path"
    descending: bool = False
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class FilePage:
    """Some files, and what the list and the search add up to."""

    # How many entries there are of each kind, before searching.
    contents: dict[str, int]
    # What the search found.
    total: int
    bytes: int
    files: list[dict[str, Any]]


def _labels(partitions: pa.ChunkedArray) -> pa.Array:
    """Write each partition as text."""
    column = partitions.combine_chunks()
    names, values = column.keys, column.items
    parts = pc.if_else(
        pc.is_null(values),
        pc.binary_join_element_wise(names, "is empty", " "),
        pc.binary_join_element_wise(names, values, "="),
    )
    return pc.binary_join(pa.ListArray.from_arrays(column.offsets, parts), "/")


def read_list(data: bytes) -> pa.Table:
    """Read a stored list, with each partition as text."""
    stored = pq.read_table(io.BytesIO(data))
    # Lists that an earlier version stored can have fewer columns.
    columns = [
        stored[field.name] if field.name in stored.column_names else pa.nulls(len(stored))
        for field in FILES
    ]
    table = pa.table(columns, names=FILES.names).cast(FILES)
    return table.append_column(_LABEL, _labels(table["partition"]))


def _matches(table: pa.Table, query: FileQuery) -> pa.Table:
    conditions = []
    if query.content is not None:
        conditions.append(pc.equal(table["content"], query.content))
    if query.partition is not None:
        conditions.append(pc.equal(table[_LABEL], query.partition))
    if query.search:
        for name in ("path", _LABEL):
            found = pc.match_substring(table[name], query.search, ignore_case=True)
            # A deletion vector inside Delta's log has no path.
            conditions.append(pc.fill_null(found, fill_value=False))
        conditions.append(pc.or_(conditions.pop(), conditions.pop()))
    if query.min_bytes is not None:
        conditions.append(pc.greater_equal(table["bytes"], query.min_bytes))
    if query.max_bytes is not None:
        conditions.append(pc.less(table["bytes"], query.max_bytes))
    # Each was made for the whole table, so they are combined before filtering.
    return table.filter(reduce(pc.and_, conditions)) if conditions else table


def size_of(table: pa.Table) -> int:
    """Add up the sizes of some entries of a list."""
    return pc.sum(table["bytes"]).as_py() or 0


def search(data: bytes, query: FileQuery) -> FilePage:
    """Search a stored list."""
    table = read_list(data)
    found = _matches(table, query)
    column = _LABEL if query.sort == "partition" else query.sort
    direction = "descending" if query.descending else "ascending"
    # Then by path, so that equal files keep their place from one page to the next.
    order = pc.sort_indices(found, sort_keys=[(column, direction), ("path", "ascending")])
    counts = pc.value_counts(table["content"]).to_pylist()
    return FilePage(
        contents={each["values"]: each["counts"] for each in counts},
        total=len(found),
        bytes=size_of(found),
        files=found.take(order.slice(query.offset, query.limit)).to_pylist(),
    )


def with_addresses(files: list[dict[str, Any]], report: dict[str, Any]) -> None:
    """Add to each file where it can be opened, if it is a Parquet file.

    Args:
        files: Rows of a list.
        report: What the last check of the table found.
    """
    delta, folder = report["format"] == "delta", (report.get("location") or "").rstrip("/")
    for file in files:
        path = file["path"]
        if path is None or file["format"] != "PARQUET":
            file["address"] = None
            continue
        # Delta encodes its paths once more than the names of the files, and leaves out the folder.
        path = unquote(path) if delta else path
        file["address"] = path if not delta or _FULL.match(path) else f"{folder}/{path}"
