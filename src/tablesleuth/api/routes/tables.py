"""Endpoints for tables."""

from fastapi import APIRouter

from tablesleuth.api.errors import http_error
from tablesleuth.schemas.tables import TableReport, TableSource
from tablesleuth.services import tables
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

router = APIRouter(prefix="/tables", tags=["tables"])


@router.post("/check")
async def check_table(source: TableSource) -> TableReport:
    """Open a table and report whether TableSleuth can read it. Changes nothing."""
    try:
        return await tables.check_table(source)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None
