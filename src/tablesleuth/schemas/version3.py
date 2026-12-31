"""Response models for what version 3 of the Iceberg format would mean for a table."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class Writer(BaseModel):
    """A program that wrote some of a table's versions."""

    name: str | None = Field(description="Empty when the versions don't say")
    library: str | None = Field(description="The version of Iceberg's own library, if it used that")
    versions: int
    last_at: datetime


class Engine(BaseModel):
    """What a program can do with version 3, by its own documentation."""

    name: str
    support: Literal["yes", "partly", "no"]
    since: str | None = Field(description="From which release on")
    limits: list[str]
    here: list[str] = Field(description="What that means for this table")
    may_have_written: bool = Field(description="Whether it could be one of the table's writers")
    source: str = Field(description="The address of the documentation")


class Version3(BaseModel):
    """What version 3 would change for a table, or what it means now."""

    format_version: int
    position_deletes: int | None = Field(description="Empty when the table doesn't say")
    equality_deletes: int | None = Field(description="Empty when the table doesn't say")
    writers: list[Writer] = Field(description="The latest first")
    engines: list[Engine]
    checked_on: date = Field(description="When the documentation was read")
    command: str | None = Field(description="Upgrades the table in Spark")
