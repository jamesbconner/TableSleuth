"""Response models for Parquet files and folders."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from tablesleuth.schemas.tables import TableFormat


class RowGroup(BaseModel):
    """One of the parts that a file's rows are split into."""

    rows: int
    bytes: int
    unpacked_bytes: int = Field(description="Before compression")
    sorted_by: list[str] = Field(description="Empty when the writer didn't say")


class ParquetShapes(BaseModel):
    """Where the shapes in a column are, as the writer noted it."""

    kinds: list[str] = Field(description="Such as point. Empty when the writer didn't say")
    x: tuple[float, float] = Field(description="Or longitude. Can go over the 180th meridian")
    y: tuple[float, float] = Field(description="Or latitude")
    z: tuple[float, float] | None


class VariantField(BaseModel):
    """A field of a variant that is stored as a column of its own."""

    name: str = Field(description="Empty for the value itself. [] stands for a list's elements")
    type: str
    bytes: int
    values: int | None = Field(description="How many are in this column. Without nulls")
    other_values: int | None = Field(
        description="How many are kept elsewhere, because they have another type"
    )


class ParquetVariant(BaseModel):
    """A column whose values can each have other fields."""

    path: str
    bytes: int = Field(description="Of all its parts")
    fields: list[VariantField] = Field(description="The others are only found by reading it all")


PartKind = Literal["header", "row group", "bloom filters", "page indexes", "footer", "other"]


class FilePart(BaseModel):
    """A part of a file, with everything of one kind that is side by side."""

    kind: PartKind = Field(description="other: something that the footer doesn't mention")
    start: int = Field(description="The place of its first byte. The file starts at 0")
    bytes: int
    row_group: int | None = Field(description="Which row group it is, starting at 0")


class ColumnPlaces(BaseModel):
    """Where the parts of a column start in the file. Empty for those that it doesn't have."""

    start: int = Field(description="Of the column. Its size says where it ends")
    dictionary: int | None
    data: int | None
    bloom_filter: int | None
    column_index: int | None = Field(description="The values of each page")
    offset_index: int | None = Field(description="Where each page is")


class ParquetColumn(BaseModel):
    """What the footer says about one column."""

    path: str = Field(description="With the columns it is inside of")
    type: str
    physical_type: str
    definition_level: int = Field(
        description="The largest: how many parts of its path can be null or repeat"
    )
    repetition_level: int = Field(description="The largest: how many parts of its path repeat")
    values: int = Field(description="Nulls included. A list has one for each element")
    nulls: int | None
    smallest: str | None = Field(description="As recorded by the writer, which can shorten text")
    largest: str | None
    bytes: int
    unpacked_bytes: int = Field(description="Before compression")
    compression: list[str]
    encodings: list[str]
    page_index: int = Field(description="In how many row groups it has one")
    bloom_filter: int = Field(description="In how many row groups it has one")
    shapes: ParquetShapes | None = Field(description="Only for geometry and geography")
    places: ColumnPlaces | None = Field(
        description="Only for a single row group, and when they can be told"
    )


class ParquetFile(BaseModel):
    """A Parquet file, as its footer describes it."""

    kind: Literal["file"]
    path: str
    bytes: int
    rows: int
    written_by: str | None
    format_version: str
    footer_bytes: int
    names: list[str] = Field(description="Of the columns, without the fields inside them")
    row_groups: list[RowGroup]
    parts: list[FilePart] | None = Field(
        description="All of the file, in order. Empty when the places can't be told"
    )
    columns: list[ParquetColumn] = Field(description="Of one row group, if that was asked for")
    variants: list[ParquetVariant]


class FolderEntry(BaseModel):
    """A file or folder. Whether a file is a Parquet file only shows when it is opened."""

    name: str
    path: str
    bytes: int | None = Field(description="Empty for a folder")
    changed_at: datetime | None


class ParquetFolder(BaseModel):
    """What is directly in a folder."""

    kind: Literal["folder"]
    path: str
    table: TableFormat | None = Field(
        description="Set when the folder is a table, whose own log says which files count"
    )
    folders: int
    files: int
    bytes: int = Field(description="Of the files directly in it")
    hidden: int = Field(description="Left out, as their names start with _ or a dot")
    entries: list[FolderEntry] = Field(description="The first 1,000, folders first")


class ParquetFiles(BaseModel):
    """The Parquet files in a folder, and in all folders in it. They are known by their names."""

    kind: Literal["files"]
    path: str
    table: TableFormat | None = Field(
        description="Set when the folder is a table, whose own log says which files count"
    )
    complete: bool = Field(description="Whether these are all files. Looking has limits")
    bytes: int = Field(description="Of the files in this list")
    others: int = Field(description="Files found whose names are not those of Parquet files")
    entries: list[FolderEntry] = Field(description="Up to 1,000. Names start below the folder")


ParquetPlace = Annotated[ParquetFile | ParquetFolder | ParquetFiles, Field(discriminator="kind")]
