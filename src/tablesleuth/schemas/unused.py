"""Response models for files that nothing uses."""

from datetime import datetime

from pydantic import BaseModel, Field


class UnusedFile(BaseModel):
    """A file in a table's folder that nothing uses."""

    path: str = Field(description="Inside the table's folder")
    bytes: int
    written_at: datetime


class UnusedFiles(BaseModel):
    """What a comparison of a table's folder with its metadata found."""

    table_uuid: str
    checked_at: datetime
    listed: int = Field(description="Files in the folder")
    files: int = Field(description="Files that nothing uses")
    bytes: int = Field(description="Their size")
    wait_days: int = Field(3, description="Files must be this old to be judged")
    recent: int = Field(description="Files that nothing uses yet, and that are too new to judge")
    elsewhere: int = Field(description="Files that the table uses outside its folder")
    largest: list[UnusedFile] = Field(description="Only the largest are listed")
    command: str | None = Field(description="Lists the same files in Spark, without deleting them")
