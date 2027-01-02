"""Endpoints for the rows that changed between two versions of a table."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.inspections import SNAPSHOT_ID
from tablesleuth.schemas.row_changes import RowChanges, RowChangesRequest
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import inspection, queries, row_changes
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(tags=["row changes"])
SnapshotQuery = Annotated[str, Query(pattern=SNAPSHOT_ID)]


@router.post(
    "/tables/{table_id}/comparison/rows",
    response_model=TaskSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def compare_rows(
    session: Session,
    table_id: int,
    before: SnapshotQuery,
    after: SnapshotQuery,
    request: RowChangesRequest | None = None,
) -> BackgroundTask:
    """Find the rows that changed between two snapshots, in the background.

    The files of both have to be listed first.
    """
    try:
        old, new = [
            await inspection.get_snapshot(session, table_id, each) for each in (before, after)
        ]
        return await row_changes.start(session, old, new, request or RowChangesRequest())
    except queries.TooLongError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/row-changes/{task_id}")
async def get_row_changes(task_id: int) -> RowChanges:
    """Return the changed rows that a task found. They are kept for an hour."""
    found = await row_changes.get_row_changes(task_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "These rows are no longer kept")
    return found
