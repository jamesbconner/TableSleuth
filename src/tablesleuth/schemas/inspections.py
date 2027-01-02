"""Response models for inspections and what they found."""

from datetime import datetime
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from tablesleuth.schemas.row_changes import RowsToRead
from tablesleuth.schemas.tables import TableReport

# The largest number that JavaScript holds exactly.
MAX_BYTES: Final = 2**53 - 1
# A number, or "current".
SNAPSHOT_ID: Final = r"^(current|\d{1,20})$"


class InspectionInfo(BaseModel):
    """An inspection that came to an end."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int | None = Field(description="Empty when the task's record was deleted")
    result: Literal["complete", "partial", "unreadable"]
    missing: list[str] = Field(description="What could not be read, and why")
    snapshot_id: str | None = Field(description="The current snapshot at that moment")
    new_snapshots: int
    started_at: datetime
    finished_at: datetime


class SnapshotInfo(BaseModel):
    """One snapshot, or Delta version. A total is empty when the table's metadata doesn't say."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_id: str
    parent_id: str | None
    committed_at: datetime
    operation: str | None
    schema_id: int | None
    totals: Literal["known", "not_read", "unavailable"] = Field(
        description="Whether the totals were read. Reading old Delta versions takes a request, "
        "and is no longer possible for some"
    )
    data_files: int | None
    delete_files: int | None
    bytes: int | None
    stored_rows: int | None = Field(description="Rows in the data files, before deletes")
    rows: int | None = Field(description="Rows that are left after deletes")
    deleted_rows: int | None = Field(
        description="Stored rows that are deleted. When rows is empty, the most that it can be"
    )
    in_table: bool = Field(description="False when the table itself no longer has it")
    is_current: bool


class SnapshotDetails(BaseModel):
    """One snapshot, or Delta version, with what its writer recorded about it."""

    snapshot: SnapshotInfo
    written_by: str | None = Field(description="The engine, if it says so")
    recorded: dict[str, str] = Field(
        description="Under the writer's own names, which are not the same for all engines. "
        "Without anything that looks like a secret"
    )


class SnapshotPage(BaseModel):
    """Some of a table's snapshots, newest first."""

    total: int
    unread: int = Field(description="Snapshots whose totals can be read on request")
    snapshots: list[SnapshotInfo]


class TrendPoint(BaseModel):
    """The totals of one version. One is empty when it was not read or the table doesn't say."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_id: str
    committed_at: datetime
    data_files: int | None
    delete_files: int | None
    bytes: int | None
    stored_rows: int | None = Field(description="Rows in the data files, before deletes")
    rows: int | None = Field(description="Rows that are left after deletes")


class Trend(BaseModel):
    """How a table changed, along the versions that lead to the current one."""

    total: int = Field(description="Versions in that line. Only the newest are listed")
    points: list[TrendPoint] = Field(description="Oldest first")


class FileSearch(BaseModel):
    """Which files of a snapshot to return."""

    content: str | None = Field(None, max_length=50, description="Only this kind")
    partition: str | None = Field(None, max_length=2000, description="Exactly this partition")
    search: str | None = Field(None, max_length=500, description="Part of a path or partition")
    min_bytes: int | None = Field(None, ge=0, le=MAX_BYTES)
    max_bytes: int | None = Field(None, ge=0, le=MAX_BYTES, description="Smaller than this")
    sort: Literal["path", "partition", "rows", "bytes"] = "path"
    descending: bool = False
    limit: int = Field(50, ge=1, le=10_000)
    offset: int = Field(0, ge=0, le=MAX_BYTES)


class FileInfo(BaseModel):
    """One file of a snapshot, or one deletion vector."""

    model_config = ConfigDict(from_attributes=True)

    content: Literal["data", "position deletes", "equality deletes", "deletion vector"]
    path: str | None = Field(description="Empty for a deletion vector inside Delta's log")
    address: str | None = Field(description="Where a Parquet file can be opened")
    applies_to: str | None = Field(description="The data file of a deletion vector, if known")
    format: str | None
    partition: list[tuple[str, str | None]] = Field(description="Names with values, in order")
    partition_label: str = Field(description="The partition as text, to search with")
    rows: int | None = Field(description="Rows it has, or deletes")
    bytes: int = Field(description="Its size. A deletion vector can be a part of a larger file")


class SizeRange(BaseModel):
    """What the entries of some sizes add up to."""

    model_config = ConfigDict(from_attributes=True)

    min_bytes: int
    max_bytes: int | None = Field(description="Smaller than this. Empty for the last range")
    files: int
    bytes: int


class FilesOfSnapshot(BaseModel):
    """Some files of a snapshot."""

    snapshot: SnapshotInfo
    stored: bool = Field(description="False when the files have not been listed, or not kept")
    contents: dict[str, int] = Field(description="Entries of each kind, before searching")
    sizes: list[SizeRange] = Field(
        description="Every range, with what the search finds when it is for any size"
    )
    total: int = Field(description="Entries that the search found")
    bytes: int = Field(description="Their size")
    files: list[FileInfo]


class ComparisonSearch(BaseModel):
    """Which snapshots to compare, and which changed files to return."""

    before: str = Field(pattern=SNAPSHOT_ID)
    after: str = Field(pattern=SNAPSHOT_ID)
    change: Literal["added", "removed", "deletes changed"] | None = None
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0, le=MAX_BYTES)


class ChangedFile(FileInfo):
    """A file, or deletion vector, that is not the same in two snapshots."""

    change: Literal["added", "removed", "deletes changed"]
    deleted_before: int | None = Field(
        description="Rows its deletion vector removed. Only for a data file whose deletes changed"
    )
    deleted_after: int | None


class ChangeGroup(BaseModel):
    """What the entries of one kind with the same change add up to."""

    model_config = ConfigDict(from_attributes=True)

    change: Literal["added", "removed", "deletes changed"]
    content: Literal["data", "position deletes", "equality deletes", "deletion vector"]
    files: int
    rows: int | None
    bytes: int


class FileComparison(BaseModel):
    """How the files of two snapshots differ."""

    model_config = ConfigDict(from_attributes=True)

    groups: list[ChangeGroup]
    unchanged: int = Field(description="Entries that are the same in both")
    total: int = Field(description="Changed entries, of the wanted kind")
    files: list[ChangedFile]


class RefInfo(BaseModel):
    """A branch or tag. The table's own settings apply to what is empty."""

    name: str
    kind: Literal["branch", "tag"]
    snapshot_id: str
    max_age_ms: int | None = Field(description="How long it is kept itself")
    min_snapshots: int | None = Field(description="How many snapshots of a branch are kept")
    max_snapshot_age_ms: int | None = Field(description="How long they are kept")


class StatisticsInfo(BaseModel):
    """A file with statistics of an Iceberg table."""

    kind: Literal["columns", "partitions"]
    snapshot_id: str
    bytes: int


class Upkeep(BaseModel):
    """What is left behind by the changes to a table."""

    commits_since_checkpoint: int | None = Field(description="Empty for Iceberg")
    old_files: int | None = Field(
        description="Files that the current version doesn't need, or empty when they could not be "
        "looked for. For Delta, those that the log no longer names are not among them"
    )
    old_bytes: int | None
    expired_files: int | None = Field(
        description="Those of them that VACUUM, or expiring old snapshots, would delete now"
    )
    expired_bytes: int | None
    problem: str | None = Field(description="Why some of these are not known")


class TableDetails(BaseModel):
    """What the table said about itself at the last inspection."""

    refs: list[RefInfo]
    properties: dict[str, str] = Field(description="Without anything that looks like a secret")
    partitioned_by: list[str]
    sorted_by: list[str]
    statistics: list[StatisticsInfo] | None = Field(
        default=None, description="Missing for Delta, and before the next inspection"
    )
    upkeep: Upkeep | None = Field(default=None, description="Missing before the next inspection")


class ColumnInfo(BaseModel):
    """One column, or one field inside a nested column."""

    model_config = ConfigDict(from_attributes=True)

    id: int | None = Field(
        description="Stays the same when it is renamed. Delta only has it with column mapping"
    )
    path: str
    nested: bool = Field(description="Whether it is a field inside another column")
    type: str
    required: bool
    comment: str | None
    default: str | None


class ColumnSearch(BaseModel):
    """What a search for one value of a column has to open."""

    id: int | None = Field(description="The same as in the schema")
    path: str = Field(description="The column's name in this version")
    bytes: int | None = Field(description="Its size in all files. Only Iceberg's metadata says it")
    files: float | None = Field(
        description="Data files on average. Empty when its values can't be searched for, or when "
        "there are too many columns. 0 when it only has nulls"
    )
    part: float | None = Field(description="The size of those files, as a part of all data files")
    without_limits: int | None = Field(
        description="Files that every search opens, as the metadata has no limits for them. Empty "
        "when the format never has limits for this type"
    )


class ColumnSearches(BaseModel):
    """What searches have to open in one version, by what its metadata says about each file."""

    files: int = Field(description="All data files")
    left_out: int = Field(description="Columns that were too many to look at")
    columns: list[ColumnSearch]


class TablePreview(BaseModel):
    """What a table is, before it is added to the library."""

    report: TableReport
    changed_at: datetime | None = Field(
        description="When the current version was written. Empty if there is none or it is unknown"
    )
    columns: list[ColumnInfo] = Field(
        description="Each followed by the fields inside it. Empty when the table can't be read"
    )


class SchemaChange(BaseModel):
    """One difference between two schemas."""

    model_config = ConfigDict(from_attributes=True)

    kind: Literal[
        "added",
        "dropped",
        "renamed",
        "type",
        "required",
        "optional",
        "comment",
        "default",
        "reordered",
    ]
    column: str | None
    before: str | None
    after: str | None


class SchemaStep(BaseModel):
    """A point in a table's history where its schema changed."""

    model_config = ConfigDict(from_attributes=True)

    when: Literal["first", "oldest", "in", "by", "after"] = Field(
        description="first: the table's first version. oldest: the oldest whose schema is known. "
        "in: this version has the change. by: some versions just before it were not read. "
        "after: some time after this version, the last with a known schema"
    )
    snapshot_id: str | None
    committed_at: datetime | None
    changes: list[SchemaChange]


class TableSchema(BaseModel):
    """A table's columns now, and how they changed."""

    columns: list[ColumnInfo]
    steps: list[SchemaStep] = Field(description="Newest first")


class SnapshotSchema(BaseModel):
    """The columns of one version."""

    snapshot: SnapshotInfo
    columns: list[ColumnInfo] | None = Field(description="Empty when they are not known")


class TableComparison(BaseModel):
    """How two snapshots of a table differ."""

    before: SnapshotInfo
    after: SnapshotInfo
    not_listed: list[str] = Field(description="Those of the two whose files are not stored")
    files: FileComparison | None = Field(description="Empty until the files of both are stored")
    rows_to_read: RowsToRead | None = Field(
        description="What comparing the rows takes. Empty until the files of both are stored"
    )
    schema_changes: list[SchemaChange] | None = Field(description="Empty when it isn't known")
