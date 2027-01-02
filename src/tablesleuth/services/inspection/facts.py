"""What an inspection reads from a table, whatever its format."""

import io
import re
from collections.abc import Mapping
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
        # Tells deletion vectors apart that are inside Delta's log, and so have no path.
        ("inline_id", pa.string()),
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


@dataclass(frozen=True)
class Ref:
    """A branch or tag of an Iceberg table. The table's own settings apply to what is None."""

    name: str
    kind: Literal["branch", "tag"]
    snapshot_id: str
    # How long it is kept itself.
    max_age_ms: int | None
    # How many of a branch's snapshots are kept, and for how long.
    min_snapshots: int | None
    max_snapshot_age_ms: int | None


@dataclass(frozen=True)
class StatisticsFact:
    """A file with statistics of an Iceberg table, such as how many different values there are."""

    kind: Literal["columns", "partitions"]
    snapshot_id: str
    bytes: int


@dataclass(frozen=True)
class Upkeep:
    """What is left behind by the changes to a table."""

    # None for Iceberg, which has nothing like it.
    commits_since_checkpoint: int | None = None
    # Files that the current version doesn't need. None when they could not be looked for.
    old_files: int | None = None
    old_bytes: int | None = None
    # Those of them that VACUUM, or expiring old snapshots, would delete now.
    expired_files: int | None = None
    expired_bytes: int | None = None
    # Why some of these are not known.
    problem: str | None = None


@dataclass(frozen=True)
class Details:
    """What a table says about itself now."""

    # Can be newer than the schema of the current snapshot. Delta always has the two together.
    schema_id: int | None
    refs: list[Ref]
    properties: dict[str, str]
    partitioned_by: list[str]
    sorted_by: list[str]
    # None for Delta, which has no such files.
    statistics: list[StatisticsFact] | None = None
    # None until an inspection has looked.
    upkeep: Upkeep | None = None


_SECRET_NAME: Final = re.compile(
    r"secret|passw|pwd|token|credential|connection.?string|signature|\bsas\b|\bauth(?!ors?\b)"
    r"|(access|account|shared|api|private|encryption|sse|customer).?key",
    re.IGNORECASE,
)
# A password in an address, a signed address, an Azure connection string, or a private key.
_SECRET_VALUE: Final = re.compile(
    r"://[^/\s@]+@|AccountKey=|SharedAccess|[?&](sig|X-Amz-Signature)=|-----BEGIN"
    r"|\b(Bearer|Basic) +[\w.~+/=-]{16}",
    re.IGNORECASE,
)


def without_secrets(properties: Mapping[str, str | None]) -> dict[str, str]:
    """Return a table's properties, with a note in place of anything that looks like a secret."""
    return {
        name: "Hidden"
        if _SECRET_NAME.search(name) or _SECRET_VALUE.search(str(value))
        else str(value)
        for name, value in sorted(properties.items())
    }


def pack(rows: list[dict[str, Any]]) -> tuple[int, bytes]:
    """Return the number of different files in a list, and the list as Parquet."""
    table = pa.Table.from_pylist(rows, schema=FILES)
    data = io.BytesIO()
    pq.write_table(table, data, compression="zstd")
    return pc.count_distinct(table["path"]).as_py(), data.getvalue()
