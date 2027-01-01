"""Response models for catalogs and AWS."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from tablesleuth.schemas.tables import TableFormat

CatalogKind = Literal["glue", "s3tables", "rest", "sqlite", "unsupported"]


class CatalogInfo(BaseModel):
    """A catalog in the user's configuration."""

    name: str
    kind: CatalogKind


class CatalogTable(BaseModel):
    """A table in a catalog that can be added to the library."""

    name: str
    format: TableFormat


class HiveTable(BaseModel):
    """A table in Glue that is a folder of Parquet files, without a log or versions."""

    name: str
    location: str
    partitioned_by: list[str]


class AwsStatus(BaseModel):
    """Whether AWS accepts the credentials."""

    state: Literal["ok", "failed", "not_set_up"]
    error: str | None = None


class LocalStatus(BaseModel):
    """Whether the local folders with tables can be read."""

    state: Literal["ok", "failed", "not_set_up"] = Field(
        description="Not set up means that there is nothing in them"
    )
    error: str | None = None


JobState = Literal["successful", "failed", "disabled", "not_yet_run", "unknown"]


class MaintenanceJob(BaseModel):
    """One kind of maintenance that AWS runs on a table."""

    kind: Literal["compaction", "snapshots", "files"]
    state: JobState
    last_run: datetime | None = None
    failure: str | None = Field(default=None, description="AWS's own words")
    settings: dict[str, int | str] = Field(default={}, description="By AWS's own names")


class Replica(BaseModel):
    """A copy that AWS keeps in another table bucket."""

    bucket: str
    region: str
    state: Literal["pending", "completed", "failed", "unknown"]
    last_update: datetime | None = None
    failure: str | None = Field(default=None, description="AWS's own words")


class MaintenanceStatus(BaseModel):
    """What AWS does for a table in S3 Tables, and whether it works."""

    jobs: list[MaintenanceJob]
    storage_class: str | None = None
    replicas: list[Replica] | None = Field(
        default=None, description="Empty without replication, and missing when that is not known"
    )
    problems: list[str] = Field(default=[], description="What could not be read, and why")
