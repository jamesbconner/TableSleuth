"""Models for the SQL console."""

from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from tablesleuth.schemas.inspections import SNAPSHOT_ID
from tablesleuth.schemas.samples import Sample


class ConsoleTable(BaseModel):
    """One version of a table in the library, and its name in the query."""

    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")]
    table_id: int
    snapshot_id: Annotated[str, StringConstraints(pattern=SNAPSHOT_ID)]


class ConsoleRequest(BaseModel):
    """A query to run."""

    # PostgreSQL can't store the character with the number zero.
    sql: Annotated[str, StringConstraints(min_length=1, max_length=20_000, pattern=r"^[^\x00]*$")]
    tables: list[ConsoleTable] = Field(max_length=10)

    @model_validator(mode="after")
    def _names_differ(self) -> Self:
        if len({each.name.lower() for each in self.tables}) < len(self.tables):
            raise ValueError("each table needs a name of its own")
        return self


class ConsoleEntry(BaseModel):
    """A query that was run."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    sql: str
    tables: list[ConsoleTable]
    created_at: datetime


class ConsoleState(BaseModel):
    """Whether the console is on, and what was run in it."""

    enabled: bool
    rows: int = Field(description="The most that a query returns")
    seconds: int = Field(description="How long a query may take")
    queries: list[ConsoleEntry] = Field(description="The last 50, newest first")


class ConsoleResult(Sample):
    """The rows of a query, or why DuckDB could not run it."""

    more_rows: bool = Field(description="Whether there are more than these")
    seconds: float
    error: str | None = Field(description="In DuckDB's words. It can have values from the tables")
