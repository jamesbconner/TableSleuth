"""What an inspection reads from a table, whatever its format."""

import io
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

# Each deletion vector has its own row, also when several are in one file.
FILES: Final = pa.schema(
    [
        ("content", pa.string()),
        ("path", pa.string()),
        # The data file that a deletion vector is for, if the table's metadata names it.
        ("applies_to", pa.string()),
        ("format", pa.string()),
        ("partition", pa.map_(pa.string(), pa.string())),
        ("spec_id", pa.int32()),
        ("rows", pa.int64()),
        ("bytes", pa.int64()),
    ]
)


# Known: what the metadata says is stored, even if it doesn't say everything.
# Not read: reading it takes time, so it only happens for new versions or on request.
# Unavailable: the table no longer has what it takes.
TotalsState = Literal["known", "not_read", "unavailable"]


@dataclass(frozen=True)
class Totals:
    """What one snapshot adds up to. A number is None when the metadata doesn't say."""

    data_files: int | None = None
    delete_files: int | None = None
    bytes: int | None = None
    stored_rows: int | None = None
    rows: int | None = None


@dataclass(frozen=True)
class SnapshotFacts:
    """One snapshot, or version."""

    snapshot_id: str
    parent_id: str | None
    committed_at: datetime
    operation: str | None
    schema_id: int | None
    totals: TotalsState
    summary: dict[str, Any]
    numbers: Totals = Totals()


@dataclass(frozen=True)
class VersionFacts:
    """What had to be read separately for a Delta version."""

    numbers: Totals
    fields: list[dict[str, Any]]


@dataclass(frozen=True)
class SchemaFacts:
    """One schema."""

    schema_id: int
    fields: list[dict[str, Any]]


@dataclass(frozen=True)
class History:
    """The snapshots of a table, oldest first."""

    # Those that may be new. Stored ones are left alone.
    snapshots: list[SnapshotFacts]
    schemas: list[SchemaFacts]
    current: str | None
    # Every snapshot that the table has now.
    present: list[str]
    # Those whose totals can't be read any more.
    unavailable: list[str]


def pack(rows: list[dict[str, Any]]) -> tuple[int, bytes]:
    """Return the number of different files in a list, and the list as Parquet."""
    table = pa.Table.from_pylist(rows, schema=FILES)
    data = io.BytesIO()
    pq.write_table(table, data, compression="zstd")
    return pc.count_distinct(table["path"]).as_py(), data.getvalue()
