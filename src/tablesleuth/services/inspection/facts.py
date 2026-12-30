"""What an inspection reads from a table, whatever its format."""

import io
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

# Each deletion vector has its own row, also when several are in one file.
FILES: Final = pa.schema(
    [
        ("content", pa.string()),
        ("path", pa.string()),
        ("format", pa.string()),
        ("partition", pa.map_(pa.string(), pa.string())),
        ("spec_id", pa.int32()),
        ("rows", pa.int64()),
        ("bytes", pa.int64()),
    ]
)


@dataclass(frozen=True)
class SnapshotFacts:
    """One snapshot. A total is None when the metadata doesn't say."""

    snapshot_id: str
    parent_id: str | None
    committed_at: datetime
    operation: str | None
    schema_id: int | None
    data_files: int | None
    delete_files: int | None
    bytes: int | None
    stored_rows: int | None
    rows: int | None
    summary: dict[str, Any]


@dataclass(frozen=True)
class SchemaFacts:
    """One schema."""

    schema_id: int
    fields: list[dict[str, Any]]


@dataclass(frozen=True)
class History:
    """The snapshots and schemas that a table has now, oldest first."""

    snapshots: list[SnapshotFacts]
    schemas: list[SchemaFacts]
    current: str | None


def pack(rows: list[dict[str, Any]]) -> tuple[int, bytes]:
    """Return the number of different files in a list, and the list as Parquet."""
    table = pa.Table.from_pylist(rows, schema=FILES)
    data = io.BytesIO()
    pq.write_table(table, data, compression="zstd")
    return pc.count_distinct(table["path"]).as_py(), data.getvalue()
