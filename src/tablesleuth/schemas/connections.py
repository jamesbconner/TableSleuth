"""Response models for catalogs and AWS."""

from typing import Literal

from pydantic import BaseModel

CatalogKind = Literal["glue", "s3tables", "rest", "sqlite", "unsupported"]


class CatalogInfo(BaseModel):
    """A catalog in the user's configuration."""

    name: str
    kind: CatalogKind


class AwsStatus(BaseModel):
    """Whether AWS accepts the credentials."""

    state: Literal["ok", "failed", "not_set_up"]
    error: str | None = None
