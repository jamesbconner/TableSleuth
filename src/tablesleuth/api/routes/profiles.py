"""Endpoints for column profiles."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.db import BackgroundTask
from tablesleuth.schemas.inspections import SNAPSHOT_ID
from tablesleuth.schemas.profiles import ProfileRequest, Profiles
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import inspection, profiles
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.queries import TooLongError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(tags=["profiles"])

SnapshotId = Annotated[str, Path(pattern=SNAPSHOT_ID)]
FilePath = Annotated[str, Query(min_length=1, max_length=2000)]
Catalog = Annotated[str | None, Query(max_length=200)]
OfTable = Annotated[int | None, Query(description="The table in the library it is from")]


@router.get("/tables/{table_id}/snapshots/{snapshot_id}/profiles")
async def get_table_profiles(session: Session, table_id: int, snapshot_id: SnapshotId) -> Profiles:
    """Return the columns of a snapshot, and the profiles of them that are kept."""
    try:
        snapshot = await inspection.get_snapshot(session, table_id, snapshot_id)
        return await profiles.profiles_of_table(session, snapshot)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.post(
    "/tables/{table_id}/snapshots/{snapshot_id}/profiles",
    response_model=TaskSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def profile_table(
    session: Session, table_id: int, snapshot_id: SnapshotId, request: ProfileRequest
) -> BackgroundTask:
    """Profile some columns of a snapshot in the background, after its deletes."""
    try:
        snapshot = await inspection.get_snapshot(session, table_id, snapshot_id)
        return await profiles.start_table(session, snapshot, request.columns)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except TooLongError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/parquet/profiles")
async def get_file_profiles(
    path: FilePath, catalog: Catalog = None, table: OfTable = None
) -> Profiles:
    """Return the profiles of a Parquet file's columns that are kept."""
    return await profiles.profiles_of_file(path, catalog, table)


@router.post("/parquet/profiles", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def profile_file(
    session: Session,
    request: ProfileRequest,
    path: FilePath,
    catalog: Catalog = None,
    table: OfTable = None,
) -> BackgroundTask:
    """Profile some columns of a Parquet file in the background, as they are stored."""
    try:
        return await profiles.start_file(session, path, catalog, table, request.columns)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except TooLongError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None
