"""Request and response models for tables."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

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
