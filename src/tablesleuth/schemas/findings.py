"""Request and response models for findings."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class EvidenceInfo(BaseModel):
    """One number behind a finding."""

    label: str
    value: int | float | str
    unit: Literal["count", "bytes", "percent", "times", "text"] = Field(
        description="A percentage is a part of one, such as 0.25"
    )


class AthenaCommandInfo(BaseModel):
    """A command for Amazon Athena."""

    text: str
    note: str = Field(description="How it differs from the one for Spark")


class FindingContent(BaseModel):
    """What was found, the last time that it was seen."""

    title: str
    evidence: list[EvidenceInfo]
    limit: str = Field(description="From when on it counts as a problem")
    why: str
    advice: str
    command: str | None = Field(description="For Spark. TableSleuth never runs it")
    athena: AthenaCommandInfo | None = Field(
        default=None,
        description="For Iceberg tables of version 2 in Glue, if Athena has such a command",
    )


class FindingInfo(BaseModel):
    """A problem of a table."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    rule: str
    subject: str = Field(description="What it is about, if a rule can find several things")
    level: Literal["low", "medium", "high"]
    state: Literal["open", "dismissed", "resolved"]
    content: FindingContent
    note: str | None = Field(description="Why the user dismissed it")
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None


class UncheckedRule(BaseModel):
    """A rule that could not run."""

    title: str
    reason: str


class TableFindings(BaseModel):
    """What is wrong with a table."""

    checked_at: datetime | None = Field(
        description="When an inspection last looked for problems. Empty before the first time"
    )
    unchecked: list[UncheckedRule] = Field(description="What could not be checked then")
    findings: list[FindingInfo] = Field(description="Open ones first, and the worst of those")


class FindingChanges(BaseModel):
    """Dismisses a finding, or restores it."""

    model_config = ConfigDict(extra="forbid")

    dismissed: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
