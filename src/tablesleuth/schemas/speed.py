"""Request and response models for speed tests."""

from datetime import datetime
from statistics import median
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from tablesleuth.schemas.inspections import SnapshotInfo

Comparison = Literal["=", "<", "<=", ">", ">="]


class SpeedInputs(BaseModel):
    """What a query is about."""

    model_config = ConfigDict(extra="forbid")

    column: Annotated[str, Field(min_length=1, max_length=1000)]
    comparison: Comparison | None = Field(None, description="Only for a kind with a condition")
    value: Annotated[str, Field(max_length=200)] | None = None

    @model_validator(mode="after")
    def _condition_is_whole(self) -> Self:
        if (self.comparison is None) != (self.value is None):
            raise ValueError("A condition needs a comparison and a value")
        return self


class SpeedRequest(SpeedInputs):
    """A query to test."""

    kind: Annotated[str, Field(max_length=50)]


class SpeedKind(BaseModel):
    """A kind of query that can be tested."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    label: str
    description: str
    has_condition: bool = Field(description="Whether it needs a comparison and a value")
    answer: str = Field(description="What its result counts, such as rows")


class Measured(BaseModel):
    """What the counted runs on one version took and read."""

    times_ms: Annotated[list[float], Field(min_length=1)]
    files: int | None = Field(description="Data files that were opened")
    row_groups: int | None
    bytes: int
    requests: int = Field(description="Reads from the storage")
    answer: int = Field(description="What the query counted, such as rows")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def median_ms(self) -> float:
        """The time in the middle."""
        return median(self.times_ms)


class SpeedResults(BaseModel):
    """The two versions next to each other."""

    before: Measured
    after: Measured
    same_answer: bool = Field(description="Whether both versions gave the same result")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def faster(self) -> Literal["before", "after"] | None:
        """The faster version. Empty when the ranges overlap, so there is no clear difference."""
        before, after = self.before.times_ms, self.after.times_ms
        if max(before) < min(after):
            return "before"
        return "after" if max(after) < min(before) else None


class SpeedTestInfo(BaseModel):
    """A test that came to an end."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    inputs: SpeedInputs
    before: SnapshotInfo
    after: SnapshotInfo
    results: SpeedResults
    engine: str
    created_at: datetime


class SpeedTests(BaseModel):
    """The tests of a table, newest first, and what can be tested."""

    kinds: list[SpeedKind]
    runs: int = Field(description="How often each version is read in a test")
    tests: list[SpeedTestInfo]


class SpeedColumn(BaseModel):
    """A column that both versions have."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    type: str


class SpeedChoice(BaseModel):
    """Two versions that can be tested."""

    before: SnapshotInfo
    after: SnapshotInfo
    columns: list[SpeedColumn] = Field(
        description="Those of the current version, where the columns of these are not known"
    )
