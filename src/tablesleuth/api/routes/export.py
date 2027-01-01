"""The endpoint for downloading what the application knows."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from tablesleuth.services.export import CopyFailedError, open_copy

router = APIRouter(tags=["health"])


@router.get(
    "/backup",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/zip": {}}}},
)
async def download_backup() -> StreamingResponse:
    """Download the database and the settings as a ZIP file. Secrets are left out of it."""
    try:
        copy = await open_copy()
    except CopyFailedError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
    name = f"tablesleuth-{datetime.now(UTC):%Y-%m-%d-%H%M%S}.zip"
    headers = {
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "no-store",
        # nginx would otherwise first store it.
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(copy, media_type="application/zip", headers=headers)
