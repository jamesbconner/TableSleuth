"""Response models for the dashboard."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _OfTable(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    table_id: int
    table_name: str


class OpenFindingInfo(_OfTable):
    """An open finding of one of the tables."""

    rule: str
    level: Literal["low", "medium", "high"]
    title: str
    subject: str = Field(description="What it is about, if a rule can find several things")
    first_seen_at: datetime


class RecentChangeInfo(_OfTable):
    """Something that an inspection noticed."""

    kind: Literal["found", "resolved", "new_versions"]
    at: datetime
    title: str | None = Field(description="Of the finding")
    versions: int | None = Field(description="How many are new")


class NotCheckedInfo(_OfTable):
    """A table of which the state is not known, or no longer."""

    reason: str


class LevelCounts(BaseModel):
    """How many open findings there are of each level."""

    low: int
    medium: int
    high: int


class DashboardInfo(BaseModel):
    """What matters about all tables."""

    model_config = ConfigDict(from_attributes=True)

    tables: int = Field(description="How many are in the library")
    levels: LevelCounts
    findings: list[OpenFindingInfo] = Field(description="The worst 50 that are open")
    changes: list[RecentChangeInfo] = Field(description="The newest 10")
    not_checked: list[NotCheckedInfo]
