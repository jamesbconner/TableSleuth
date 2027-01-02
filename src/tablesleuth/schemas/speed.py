"""Request and response models for speed tests."""

from datetime import datetime
from functools import cache
from math import comb
from statistics import median
from typing import Annotated, Final, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from tablesleuth.schemas.inspections import SnapshotInfo

Comparison = Literal["=", "<", "<=", ">", ">="]
Runs = Literal[5, 10, 20]
RUNS_OFFERED: Final[tuple[Runs, ...]] = get_args(Runs)
USUAL_RUNS: Final[Runs] = 5

# A difference counts as clear when chance alone shows one as large in fewer than 1 of 100 tests.
_BY_CHANCE: Final = 0.01


@cache
def _orders(before: int, after: int, pairs: int) -> int:
    """Count the orders of all runs in which this many pairs have the run before in front."""
    if pairs < 0 or pairs > before * after:
        return 0
    if before == 0 or after == 0:
        return 1
    # The last run of all is one before, or one after, which has all those before in front.
    return _orders(before - 1, after, pairs) + _orders(before, after - 1, pairs - before)


@cache
def _exceptions_allowed(before: int, after: int) -> int:
    """Return in how many pairs of runs the slower version may still win. None at all is -1.

    This is the test by Mann and Whitney. Unlike comparing the slowest run of one version with the
    fastest of the other, it doesn't get stricter with every run.
    """
    allowed, orders = -1, 0
    while (orders := orders + _orders(before, after, allowed + 1)) * 2 < _BY_CHANCE * comb(
        before + after, before
    ):
        allowed += 1
    return allowed


class SpeedInputs(BaseModel):
    """What a query is about."""

    model_config = ConfigDict(extra="forbid")

    column: Annotated[str, Field(min_length=1, max_length=1000)] | None = Field(
        None, description="For every kind but the user's own query"
    )
    comparison: Comparison | None = Field(None, description="Only for a kind with a condition")
    value: Annotated[str, Field(max_length=200)] | None = None
    # PostgreSQL can't store the character with the number zero.
    sql: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"^[^\x00]*$")] | None = Field(
        None, description="Only for the user's own query"
    )

    @model_validator(mode="after")
    def _condition_is_whole(self) -> Self:
        if (self.comparison is None) != (self.value is None):
            raise ValueError("A condition needs a comparison and a value")
        return self


class SpeedRequest(SpeedInputs):
    """A query to test."""

    kind: Annotated[str, Field(max_length=50)]
    runs: Runs = Field(USUAL_RUNS, description="How often each version is measured")


class SpeedKind(BaseModel):
    """A kind of query that can be tested."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    label: str
    description: str
    has_condition: bool = Field(description="Whether it needs a comparison and a value")
    has_sql: bool = Field(description="Whether it needs a query, and no column")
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
        """The faster version. Empty when the difference could be chance."""
        before, after = self.before.times_ms, self.after.times_ms
        allowed = _exceptions_allowed(len(before), len(after))
        if sum(each >= other for each in before for other in after) <= allowed:
            return "before"
        slower = sum(each >= other for each in after for other in before)
        return "after" if slower <= allowed else None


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
    own_queries: bool = Field(description="Whether the kind that needs a query is turned on")
    runs: list[Runs] = Field(
        description="How often each version can be measured, the usual number first. One more read "
        "comes before, which doesn't count"
    )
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
