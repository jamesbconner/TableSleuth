"""Endpoints for the library of tables."""

from collections.abc import Sequence

from fastapi import APIRouter, HTTPException, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import http_error
from tablesleuth.db import TrackedTable
from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.tables import LibraryTable, TableChanges, TableSource
from tablesleuth.services import library
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.library import AlreadyAddedError

router = APIRouter(prefix="/tables", tags=["tables"])


@router.get("", response_model=list[LibraryTable])
async def list_tables(session: Session) -> Sequence[TrackedTable]:
    """List every table in the library, by name."""
    return await library.list_tables(session)


@router.post("", response_model=LibraryTable, status_code=status.HTTP_201_CREATED)
async def add_table(session: Session, source: TableSource) -> TrackedTable:
    """Check a table and add it to the library. The table itself is only read."""
    try:
        return await library.add_table(session, source)
    except AlreadyAddedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.get("/{table_id}", response_model=LibraryTable)
async def get_table(session: Session, table_id: int) -> TrackedTable:
    """Return one table with the report of its last check."""
    try:
        return await library.get_table(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.post("/{table_id}/check", response_model=LibraryTable)
async def check_table(session: Session, table_id: int) -> TrackedTable:
    """Check a table again. When it can't be opened, the answer says why in ``check_error``."""
    try:
        return await library.check_again(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.get("/{table_id}/maintenance")
async def get_maintenance(session: Session, table_id: int) -> MaintenanceStatus:
    """Return how AWS's maintenance is going, for a table in S3 Tables."""
    try:
        return await library.maintenance(session, table_id)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.patch("/{table_id}", response_model=LibraryTable)
async def rename_table(session: Session, table_id: int, changes: TableChanges) -> TrackedTable:
    """Change the name a table has in the library."""
    try:
        return await library.rename_table(session, table_id, changes.name)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.delete("/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_table(session: Session, table_id: int) -> None:
    """Take a table out of the library. The table itself is not touched."""
    try:
        await library.remove_table(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
