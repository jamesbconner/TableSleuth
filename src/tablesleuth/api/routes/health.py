"""Health and status endpoints."""

from fastapi import APIRouter, Response, status

from tablesleuth import __version__
from tablesleuth.schemas.health import ServiceStatus, SystemStatus
from tablesleuth.services.health import check_all, check_storage

router = APIRouter(tags=["health"])


def _summary(services: list[ServiceStatus]) -> SystemStatus:
    return SystemStatus(
        ok=all(service.ok for service in services), version=__version__, services=services
    )


@router.get("/health", responses={503: {"model": SystemStatus}})
async def health(response: Response) -> SystemStatus:
    """Report whether the API can work, with a 503 when it can't. Used by container checks."""
    summary = _summary(await check_storage())
    if not summary.ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return summary


@router.get("/status")
async def system_status() -> SystemStatus:
    """Report the state of every service, always with a 200 so the page can show the details."""
    return _summary(await check_all())
