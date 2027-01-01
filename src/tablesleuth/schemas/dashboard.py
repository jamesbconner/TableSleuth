"""Response models for the dashboard."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _OfTable(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    table_id: int
    table_name: str


class RecentChangeInfo(_OfTable):
    """Something that an inspection noticed."""

    kind: Literal["found", "resolved", "new_versions"]
    at: datetime
    title: str | None = Field(description="Of the finding")
    versions: int | None = Field(description="How many are new")


class RecentChanges(BaseModel):
    """What inspections noticed in the last 7 days."""

    total: int = Field(description="How many there are, also those that are not in the list")
    changes: list[RecentChangeInfo] = Field(description="Newest first")


class NotCheckedInfo(_OfTable):
    """A table of which the state is not known, or no longer."""

    reason: str


class LevelCounts(BaseModel):
    """How many open findings there are of each level."""

    low: int
    medium: int
    high: int


class TableLevelsInfo(_OfTable, LevelCounts):
    """How many open findings of each level a table has."""


class RecentCountsInfo(BaseModel):
    """How much inspections noticed in the last 7 days."""

    model_config = ConfigDict(from_attributes=True)

    found: int = Field(description="Findings that are new")
    resolved: int
    new_versions: int = Field(description="Inspections that found new versions")


class DashboardInfo(BaseModel):
    """What matters about all tables."""

    model_config = ConfigDict(from_attributes=True)

    tables: int = Field(description="How many are in the library")
    levels: LevelCounts
    by_table: list[TableLevelsInfo] = Field(
        description="Only tables that have open findings, the worst first"
    )
    recent: RecentCountsInfo
    not_checked: list[NotCheckedInfo]
