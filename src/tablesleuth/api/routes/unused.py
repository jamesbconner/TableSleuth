"""Endpoints for files that nothing uses."""

from fastapi import APIRouter, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.schemas.unused import UnusedFiles
from tablesleuth.services import unused
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(prefix="/tables/{table_id}/unused-files", tags=["tables"])


@router.get("")
async def get_unused_files(session: Session, table_id: int) -> UnusedFiles | None:
    """Return the unused files that were found last, or nothing if nobody has looked yet."""
    try:
        return await unused.latest(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.post("", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def find_unused_files(session: Session, table_id: int) -> BackgroundTask:
    """Look for unused files of an Iceberg table in the background. Nothing is deleted."""
    try:
        return await unused.start(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None
