"""What rules know about a table, and what they return."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol

import pyarrow as pa
import pyarrow.compute as pc

from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.tables import CatalogSource, PathSource, TableFormat
from tablesleuth.services.findings.athena import AthenaCommand, AthenaCommands

if TYPE_CHECKING:
    # An inspection runs the rules, so importing these for real would go in a circle.
    from tablesleuth.services.inspection.column_searches import ColumnSearches
    from tablesleuth.services.inspection.facts import Ref, SnapshotFacts, StatisticsFact

Level = Literal["low", "medium", "high"]
LEVELS: Final[tuple[Level, ...]] = ("low", "medium", "high")
Unit = Literal["count", "bytes", "percent", "times", "text"]


BAD_NUMBER: Final = "The table's metadata has a number that can't be right"
AWS_COMPACTS: Final = "AWS compacts tables in S3 Tables by itself. See its state in the overview."


def level_of(
    value: float, limits: Sequence[float], levels: Sequence[Level] = LEVELS
) -> Level | None:
    """Return the level of the last limit that a value reaches."""
    passed = sum(value >= limit for limit in limits)
    return levels[passed - 1] if passed else None


class NotKnownError(Exception):
    """A rule lacks something it needs. The message says what, in words for the user."""


@dataclass(frozen=True)
class Evidence:
    """One number behind a finding."""

    label: str
    value: int | float | str
    unit: Unit = "count"


@dataclass(frozen=True)
class Problem:
    """What a rule found."""

    level: Level
    evidence: list[Evidence]
    # From when on it counts as a problem, in words.
    limit: str
    # Why it matters, and what to do about it.
    why: str
    advice: str
    # For Spark. None when there is no single right one.
    command: str | None = None
    # The same for Athena, where it can be used.
    athena: AthenaCommand | None = None
    # What it is about, if a rule can find several things in one table.
    subject: str = ""


@dataclass(frozen=True)
class Commands:
    """Commands for Spark that name the table. None where its name in Spark isn't known."""

    compact: str | None = None
    compact_deletes: str | None = None
    expire: str | None = None
    rewrite_manifests: str | None = None
    statistics: str | None = None
    vacuum: str | None = None
    deletion_vectors: str | None = None
    unused_files: str | None = None
    version_3: str | None = None

    def z_order(self, columns: Sequence[str]) -> str | None:
        """Return the command that puts files in Z-order."""
        if self.compact is None or not all(name.isprintable() for name in columns):
            return None
        names = ", ".join(".".join(_name(part) for part in each.split(".")) for each in columns)
        return f"{self.compact} ZORDER BY ({names})"


@dataclass(frozen=True)
class Partition:
    """What the data files of one partition add up to."""

    label: str
    files: int
    bytes: int
    small_files: int
    small_bytes: int


class Change(Protocol):
    """One version of a Delta table, as it was read or stored."""

    @property
    def operation(self) -> str | None:
        """What made it, such as UPDATE."""

    @property
    def summary(self) -> dict[str, Any]:
        """What the log says about it."""


@dataclass(frozen=True)
class Unused:
    """Files that nothing needs any more."""

    files: int
    bytes: int


@dataclass(frozen=True)
class Manifest:
    """One of the files that list the files of an Iceberg snapshot."""

    # Data files and delete files are never in the same one, nor are different partitionings.
    content: str
    spec_id: int
    bytes: int


@dataclass(frozen=True)
class IcebergFacts:
    """What the metadata of an Iceberg table says."""

    now: datetime
    current: str | None
    snapshots: Sequence[SnapshotFacts]
    refs: Sequence[Ref]
    statistics: Sequence[StatisticsFact]
    # What expiring old snapshots would delete. None when that is not known.
    unused: Unused | None = None
    # Those of the current snapshot, or why they are not known.
    manifests: Sequence[Manifest] | str = ()


@dataclass(frozen=True)
class Layout:
    """The order that a table's files should have, and what they have."""

    # Or else Z-ordered.
    clustered: bool
    columns: list[str]
    # One entry for each file, here and below.
    partitions: list[str]
    bytes: list[int]
    # For each column, the smallest and largest value in each file.
    ranges: dict[str, list[tuple[Any, Any]]]


@dataclass(frozen=True)
class DeltaFacts:
    """What the log of a Delta table says. Text in place of a fact says why it is not known."""

    commits_since_checkpoint: int
    unused: Unused | str
    layout: Layout | str | None
    # Updates, deletes and merges, among others.
    changes: Sequence[Change]


@dataclass(frozen=True)
class TableFacts:
    """What is known about the current version of a table."""

    format: TableFormat
    # The list of its files, or None if it could not be read.
    files: pa.Table | None
    partitioned: bool
    # What searches have to open, or None if the files could not be read.
    searches: ColumnSearches | None = None
    properties: Mapping[str, str] = field(default_factory=dict)
    # None for a Delta table.
    iceberg: IcebergFacts | None = None
    # None for an Iceberg table.
    delta: DeltaFacts | None = None
    # AWS looks after these by itself, and nobody else has to.
    in_s3_tables: bool = False
    # How AWS's work goes, or why that is not known.
    maintenance: MaintenanceStatus | None = None
    maintenance_error: str = ""
    commands: Commands = Commands()
    athena: AthenaCommands = field(default_factory=AthenaCommands)

    def of_kind(self, *kinds: str) -> pa.Table:
        """Return the files of some kinds.

        Raises:
            NotKnownError: The list of files could not be read.
        """
        if self.files is None:
            raise NotKnownError("The list of files could not be read")
        return self.files.filter(pc.is_in(self.files["content"], pa.array(kinds)))

    def partitions(self, small_file_bytes: int) -> list[Partition]:
        """Add up the data files of each partition.

        Raises:
            NotKnownError: The list of files could not be read.
        """
        data = self.of_kind("data")
        small = pc.less(data["bytes"], small_file_bytes)
        data = data.append_column("small", pc.cast(small, pa.int64()))
        data = data.append_column("small_bytes", pc.if_else(small, data["bytes"], 0))
        # With the layout, because tables can change how they are partitioned.
        found = data.group_by(["spec_id", "partition_label"]).aggregate(
            [("bytes", "count"), ("bytes", "sum"), ("small", "sum"), ("small_bytes", "sum")]
        )
        return [
            Partition(
                each["partition_label"],
                each["bytes_count"],
                each["bytes_sum"],
                each["small_sum"],
                each["small_bytes_sum"],
            )
            for each in found.to_pylist()
        ]


_PLAIN: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _name(part: str) -> str:
    """Write one part of a table's name for Spark."""
    return part if _PLAIN.fullmatch(part) else "`" + part.replace("`", "``") + "`"


def _text(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _delta_commands(table: str) -> Commands:
    return Commands(
        compact=f"OPTIMIZE {table}",
        compact_deletes=f"REORG TABLE {table} APPLY (PURGE)",
        vacuum=f"VACUUM {table}",
        unused_files=f"VACUUM {table} DRY RUN",
        deletion_vectors=(
            f"ALTER TABLE {table} SET TBLPROPERTIES ('delta.enableDeletionVectors' = true)"
        ),
    )


def commands_for(source: CatalogSource | PathSource, table_format: TableFormat) -> Commands:
    """Return the commands for a table, by the name that the user has for it."""
    parts = (
        [source.catalog, *source.namespace, source.table]
        if isinstance(source, CatalogSource)
        else [source.path]
    )
    # Such a name could hide a part of the command that the user copies.
    if any(not character.isprintable() for part in parts for character in part):
        return Commands()
    if table_format == "delta":
        return _delta_commands(
            "delta.`" + source.path.replace("`", "``") + "`"
            if isinstance(source, PathSource)
            # Without the catalog: Spark only has Delta tables in its own one, which can be Glue.
            else ".".join(_name(part) for part in parts[1:])
        )
    if isinstance(source, PathSource):
        return Commands()
    name = _text(".".join(_name(part) for part in parts[1:]))

    def procedure(procedure: str, options: str = "", more: str = "") -> str:
        ending = f", options => map({options})" if options else more
        return f"CALL {_name(source.catalog)}.system.{procedure}(table => {name}{ending})"

    return Commands(
        # Otherwise Iceberg leaves partitions with fewer than five files as they are.
        compact=procedure("rewrite_data_files", "'min-input-files', '2'"),
        # Without these, only files with many deleted rows are rewritten.
        compact_deletes=procedure(
            "rewrite_data_files", "'delete-file-threshold', '1', 'remove-dangling-deletes', 'true'"
        ),
        # Uses the table's own settings.
        expire=procedure("expire_snapshots"),
        rewrite_manifests=procedure("rewrite_manifests"),
        statistics=procedure("compute_table_stats"),
        # Only lists them. Without the last part it deletes.
        unused_files=procedure("remove_orphan_files", more=", dry_run => true"),
        version_3=(
            f"ALTER TABLE {'.'.join(_name(part) for part in parts)} "
            "SET TBLPROPERTIES ('format-version' = '3')"
        ),
    )
