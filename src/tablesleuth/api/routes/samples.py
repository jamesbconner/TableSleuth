"""Endpoints for a few rows of a table or Parquet file."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.inspections import SNAPSHOT_ID
from tablesleuth.schemas.samples import Sample, SampleRequest
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import inspection, queries, samples
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(tags=["samples"])


@router.post(
    "/tables/{table_id}/snapshots/{snapshot_id}/sample",
    response_model=TaskSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def sample_table(
    session: Session,
    table_id: int,
    snapshot_id: Annotated[str, Path(pattern=SNAPSHOT_ID)],
    request: SampleRequest | None = None,
) -> BackgroundTask:
    """Read some rows of a snapshot in the background, after its deletes."""
    try:
        arguments = samples.arguments_for(request or SampleRequest())
        snapshot = await inspection.get_snapshot(session, table_id, snapshot_id)
        return await inspection.start(
            session,
            table_id,
            samples.SAMPLE_TABLE,
            snapshot_id=snapshot.snapshot_id,
            **arguments,
        )
    except queries.TooLongError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.post("/parquet/sample", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def sample_file(
    session: Session,
    path: Annotated[str, Query(min_length=1, max_length=2000)],
    catalog: Annotated[str | None, Query(max_length=200)] = None,
    table: Annotated[int | None, Query(description="The table in the library it is from")] = None,
    request: SampleRequest | None = None,
) -> BackgroundTask:
    """Read the first rows of a Parquet file in the background, as they are stored."""
    try:
        arguments = samples.arguments_for(request or SampleRequest())
        return await queries.start_file(
            session, samples.SAMPLE_FILE, path, catalog, table, **arguments
        )
    except queries.TooLongError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/samples/{task_id}")
async def get_sample(task_id: int) -> Sample:
    """Return the rows that a task read. They are kept for an hour."""
    found = await samples.get_sample(task_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "These rows are no longer kept")
    return found
