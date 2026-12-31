"""Response models for inspections and what they found."""

from datetime import datetime
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

# The largest number that JavaScript holds exactly.
MAX_BYTES: Final = 2**53 - 1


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
    in_table: bool = Field(description="False when the table itself no longer has it")
    is_current: bool


class SnapshotPage(BaseModel):
    """Some of a table's snapshots, newest first."""

    total: int
    unread: int = Field(description="Snapshots whose totals can be read on request")
    snapshots: list[SnapshotInfo]


class FileSearch(BaseModel):
    """Which files of a snapshot to return."""

    content: str | None = Field(None, max_length=50, description="Only this kind")
    partition: str | None = Field(None, max_length=2000, description="Exactly this partition")
    search: str | None = Field(None, max_length=500, description="Part of a path or partition")
    min_bytes: int | None = Field(None, ge=0, le=MAX_BYTES)
    max_bytes: int | None = Field(None, ge=0, le=MAX_BYTES, description="Smaller than this")
    sort: Literal["path", "partition", "rows", "bytes"] = "path"
    descending: bool = False
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0, le=MAX_BYTES)


class FileInfo(BaseModel):
    """One file of a snapshot, or one deletion vector."""

    model_config = ConfigDict(from_attributes=True)

    content: Literal["data", "position deletes", "equality deletes", "deletion vector"]
    path: str | None = Field(description="Empty for a deletion vector inside Delta's log")
    applies_to: str | None = Field(description="The data file of a deletion vector, if known")
    format: str | None
    partition: list[tuple[str, str | None]] = Field(description="Names with values, in order")
    partition_label: str = Field(description="The partition as text, to search with")
    rows: int | None = Field(description="Rows it has, or deletes")
    bytes: int = Field(
        description="Its size. For a deletion vector of Iceberg, that of the whole file it is in"
    )


class FilesOfSnapshot(BaseModel):
    """Some files of a snapshot."""

    snapshot: SnapshotInfo
    stored: bool = Field(description="False when the files have not been listed, or not kept")
    contents: dict[str, int] = Field(description="Entries of each kind, before searching")
    total: int = Field(description="Entries that the search found")
    bytes: int = Field(description="Their size")
    files: list[FileInfo]
