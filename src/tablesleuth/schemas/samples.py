"""Response model for a few rows of a table or file."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field


class SampleRequest(BaseModel):
    """What to read."""

    rows: int = Field(default=100, ge=1, le=1000)
    columns: list[Annotated[str, Field(max_length=1000, pattern=r"^[^\x00]+$")]] | None = Field(
        default=None,
        min_length=1,
        max_length=500,
        description="Names of whole columns. All, if left out",
    )


class SampleColumn(BaseModel):
    """A column of a sample."""

    name: str
    type: str = Field(description="In DuckDB's words")
    can_show: bool = Field(description="False for types whose values are left out")


class Sample(BaseModel):
    """Some rows. Every value is text, so that no number loses digits."""

    columns: list[SampleColumn] = Field(
        description="The first 500, or fewer when there are many rows"
    )
    more_columns: int = Field(description="How many are left out")
    rows: list[list[str | None]] = Field(description="Long values are cut, and end with …")
    read_at: datetime
