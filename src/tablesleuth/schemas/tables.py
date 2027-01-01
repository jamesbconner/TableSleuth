"""Request and response models for tables."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

TableFormat = Literal["iceberg", "delta"]


class CatalogSource(BaseModel):
    """A table in one of the user's catalogs."""

    kind: Literal["catalog"]
    catalog: str
    namespace: Annotated[list[str], Field(min_length=1)]
    table: str


class PathSource(BaseModel):
    """A table's folder, or an Iceberg metadata file, on S3 or in the local tables folder."""

    kind: Literal["path"]
    path: Annotated[str, Field(min_length=1, max_length=2000)]


TableSource = Annotated[CatalogSource | PathSource, Field(discriminator="kind")]
_SOURCE: TypeAdapter[CatalogSource | PathSource] = TypeAdapter(TableSource)


def read_source(stored: dict[str, Any]) -> CatalogSource | PathSource:
    """Read a source that was stored in the database."""
    return _SOURCE.validate_python(stored)


class TableReport(BaseModel):
    """Whether TableSleuth can read a table, and what it found out while opening it."""

    result: Literal["readable", "limited", "unreadable"]
    format: TableFormat
    problems: list[str] = Field(default=[], description="Why it is limited or unreadable")
    format_version: str | None = None
    features: list[str] = Field(default=[], description="Optional parts of the format in use")
    last_writer: str | None = Field(default=None, description="The engine, if the table says so")
    table_id: str | None = Field(default=None, description="Changes when a table is recreated")
    location: str | None = None
    files: int | None = Field(default=None, description="Data files in the current version")
    bytes: int | None = Field(
        default=None, description="Size of the current version, deletes included"
    )
    rows: int | None = Field(default=None, description="Empty when the metadata can't tell")


class LibraryTable(BaseModel):
    """A table in the library."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source: TableSource
    report: TableReport
    reported_at: datetime
    check_error: str | None = Field(description="Why the latest check could not open the table")
    recreated_at: datetime | None = Field(
        description="When a check last found another table under the same name"
    )
    created_at: datetime


class TableBelow(BaseModel):
    """A table that a search of folders found."""

    name: str = Field(description="Its path from the folder that was searched. Empty for that one")
    path: str
    format: TableFormat
    library_id: int | None = Field(description="The table in the library that is at this place")


class TablesBelow(BaseModel):
    """The Iceberg and Delta tables in a folder, and in all folders in it."""

    path: str
    complete: bool = Field(description="False when there is too much to look at all of it")
    tables: list[TableBelow]


class CatalogChoice(BaseModel):
    """The catalog that a table in the library is in now."""

    catalog: Annotated[str, Field(min_length=1, max_length=200)]


class TableChanges(BaseModel):
    """What can be changed about a table in the library."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
