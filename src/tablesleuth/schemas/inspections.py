"""Response models for inspections and what they found."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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
    """One snapshot. A total is empty when the table's metadata doesn't say."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_id: str
    parent_id: str | None
    committed_at: datetime
    operation: str | None
    schema_id: int | None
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
    snapshots: list[SnapshotInfo]
