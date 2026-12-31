"""Endpoints for the SQL console."""

from fastapi import APIRouter, HTTPException, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.config import settings
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.console import (
    ConsoleEntry,
    ConsoleRequest,
    ConsoleResult,
    ConsoleState,
)
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import console
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(prefix="/console", tags=["console"])


@router.get("")
async def get_console(session: Session) -> ConsoleState:
    """Return whether the console is on, its limits, and the last queries."""
    return ConsoleState(
        enabled=settings.sql_console,
        rows=console.ROWS,
        seconds=console.SECONDS,
        queries=[ConsoleEntry.model_validate(each) for each in await console.list_queries(session)],
    )


@router.post("/queries", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def start_query(session: Session, request: ConsoleRequest) -> BackgroundTask:
    """Run a SELECT in the background, on versions of tables in the library."""
    try:
        return await console.start(session, request)
    except console.TurnedOffError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    except console.RefusedError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/results/{task_id}")
async def get_result(task_id: int) -> ConsoleResult:
    """Return the rows of a query. They are kept for an hour."""
    found = await console.get_result(task_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "These rows are no longer kept")
    return found
