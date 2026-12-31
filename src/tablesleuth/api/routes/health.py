"""Health and status endpoints."""

from fastapi import APIRouter, Response, status

from tablesleuth import __version__
from tablesleuth.schemas.health import Health, SystemStatus
from tablesleuth.services.health import check_all, check_storage

router = APIRouter(tags=["health"])


@router.get("/health", responses={503: {"model": Health}})
async def health(response: Response) -> Health:
    """Report whether the API can work, with a 503 when it can't. Used by container checks."""
    ok = all(service.ok for service in await check_storage())
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Health(ok=ok)


@router.get("/status")
async def system_status() -> SystemStatus:
    """Report the state of every service, always with a 200 so the page can show the details."""
    services = await check_all()
    return SystemStatus(
        ok=all(service.ok for service in services), version=__version__, services=services
    )
