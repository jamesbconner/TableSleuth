"""Response models for the health and status endpoints."""

from typing import Literal

from pydantic import BaseModel

ServiceName = Literal["database", "redis", "worker"]


class Health(BaseModel):
    """Whether the API can work. Everyone may see this, so it says nothing else."""

    ok: bool


class ServiceStatus(BaseModel):
    """Whether one service can be used, and what is wrong when it can't."""

    name: ServiceName
    ok: bool
    error: str | None = None


class SystemStatus(BaseModel):
    """The state of the application and the services it depends on."""

    ok: bool
    version: str
    services: list[ServiceStatus]
