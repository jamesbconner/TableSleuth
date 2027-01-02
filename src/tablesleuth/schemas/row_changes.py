"""Models for the rows that changed between two versions of a table."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from tablesleuth.schemas.samples import SampleColumn

Cells = list[str | None]


class RowChangesRequest(BaseModel):
    """What to find out."""

    key: list[Annotated[str, Field(max_length=1000, pattern=r"^[^\x00]+$")]] = Field(
        default=[],
        max_length=20,
        description="Columns that identify a row. With them, a row with other values counts as "
        "changed, and not as one removed and one added",
    )


class RowsToRead(BaseModel):
    """What has to be read to compare the rows of two versions."""

    files: int = Field(description="Data files of both versions")
    bytes: int = Field(description="Their size, with their deletes")
    every_file: bool = Field(description="False when files that are the same in both are left out")
    times: int = Field(description="How often each can be read")
    columns: list[str] = Field(description="Those that both versions have, if that is known")


class ChangedRow(BaseModel):
    """A row that has other values in the second version."""

    before: Cells
    after: Cells
    changed: list[int] = Field(description="Positions of the columns with other values")


class ColumnChanges(BaseModel):
    """A column that has other values in some of the changed rows."""

    name: str
    rows: int


class RowChanges(BaseModel):
    """The rows that differ between two versions. Every value is text, and long ones are cut."""

    added: int
    removed: int
    changed: int | None = Field(description="Empty when no columns were named to identify a row")
    key: list[str]
    columns: list[SampleColumn] = Field(description="The first 500 that both versions have")
    more_columns: int = Field(description="How many others both have")
    not_compared: list[str] = Field(description="Columns that only one of the versions has")
    # At most 50 of each. Which ones is arbitrary, but they are in order.
    added_rows: list[Cells] = Field(description="Some of them, each different row once")
    removed_rows: list[Cells]
    changed_rows: list[ChangedRow]
    changed_columns: list[ColumnChanges]
    every_file: bool = Field(description="False when files that are the same in both were left out")
    read_at: datetime
