"""Endpoint for what version 3 of the Iceberg format would mean for a table."""

from fastapi import APIRouter

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import http_error
from tablesleuth.schemas.version3 import Version3
from tablesleuth.services import version3
from tablesleuth.services.connections import NotFoundError

router = APIRouter(prefix="/tables", tags=["tables"])


@router.get("/{table_id}/version-3")
async def get_version_3(session: Session, table_id: int) -> Version3 | None:
    """Return what version 3 means for an Iceberg table, or nothing before its inspection."""
    try:
        return await version3.look_at(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
