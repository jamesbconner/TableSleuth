"""What rules know about a table, and what they return."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final, Literal

import pyarrow as pa
import pyarrow.compute as pc

from tablesleuth.schemas.tables import CatalogSource, PathSource, TableFormat

Level = Literal["low", "medium", "high"]
LEVELS: Final[tuple[Level, ...]] = ("low", "medium", "high")
Unit = Literal["count", "bytes", "percent", "times", "text"]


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
    # What it is about, if a rule can find several things in one table.
    subject: str = ""


@dataclass(frozen=True)
class Commands:
    """Commands for Spark that name the table. None where its name in Spark isn't known."""

    compact: str | None = None
    compact_deletes: str | None = None


@dataclass(frozen=True)
class Partition:
    """What the data files of one partition add up to."""

    label: str
    files: int
    bytes: int
    small_files: int
    small_bytes: int


@dataclass(frozen=True)
class TableFacts:
    """What is known about the current version of a table."""

    format: TableFormat
    # The list of its files, or None if it could not be read.
    files: pa.Table | None
    partitioned: bool
    properties: Mapping[str, str] = field(default_factory=dict)
    # AWS compacts these by itself, and nobody else has to.
    in_s3_tables: bool = False
    commands: Commands = Commands()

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
    if isinstance(source, PathSource):
        if table_format != "delta":
            return Commands()
        table = "delta.`" + source.path.replace("`", "``") + "`"
        return Commands(f"OPTIMIZE {table}", f"REORG TABLE {table} APPLY (PURGE)")
    name = _text(".".join(_name(part) for part in parts[1:]))
    rewrite = f"CALL {_name(source.catalog)}.system.rewrite_data_files(table => {name}"
    # Otherwise Iceberg leaves partitions with fewer than five files as they are.
    small = "map('min-input-files', '2')"
    # Without these, only files with many deleted rows are rewritten.
    deletes = "map('delete-file-threshold', '1', 'remove-dangling-deletes', 'true')"
    return Commands(f"{rewrite}, options => {small})", f"{rewrite}, options => {deletes})")
