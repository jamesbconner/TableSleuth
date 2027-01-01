"""Request and response models for column profiles."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

COLUMNS_AT_ONCE = 20


class ProfileRequest(BaseModel):
    """Which columns to profile. Their names, without the fields inside them."""

    model_config = ConfigDict(extra="forbid")

    columns: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=1000)]],
        Field(min_length=1, max_length=COLUMNS_AT_ONCE),
    ]


class ValueCount(BaseModel):
    """How often a value is in a column."""

    value: str
    count: int


class Bin(BaseModel):
    """A part of a column's range, with how many values are in it."""

    first: str
    last: str
    count: int


class ColumnProfile(BaseModel):
    """What is in one column. Values are text, so that no number loses digits."""

    name: str
    type: str = Field(description="In DuckDB's words")
    rows: int
    nulls: int
    distinct: int | None = Field(description="Different values. Empty for nested columns")
    distinct_is_exact: bool
    smallest: str | None = Field(description="Without infinite values and those not a number")
    largest: str | None
    not_finite: int = Field(description="Values that are infinite or not a number")
    average: float | None
    deviation: float | None = Field(description="Standard deviation of a sample")
    quartiles: list[str] | None = Field(description="Estimates of 25%, 50% and 75%")
    shortest: int | None = Field(description="Characters, for text")
    longest: int | None
    empty: int | None = Field(description="Texts without any characters")
    bins: list[Bin] | None = Field(description="How numbers, dates and times are spread")
    top: list[ValueCount] | None = Field(
        description="The most common values, counted exactly. Empty when there are too many "
        "different ones to count, and for nested columns"
    )
    read_at: datetime = Field(description="The same for all columns that were read together")


class ProfiledColumn(BaseModel):
    """A column that can be profiled."""

    name: str
    type: str


class Profiles(BaseModel):
    """The columns of a table's version or a file, and the profiles that are kept."""

    columns: list[ProfiledColumn] = Field(
        description="As in the current version, if this one's have not been read. Empty for a file"
    )
    profiles: list[ColumnProfile] = Field(description="They are kept for a week")
