"""Endpoints for the user's catalogs and AWS."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from tablesleuth.schemas.connections import AwsStatus, CatalogInfo
from tablesleuth.services import connections
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

router = APIRouter(tags=["connections"])


def _http_error(error: ConnectionFailedError | NotFoundError) -> HTTPException:
    missing = isinstance(error, NotFoundError)
    code = status.HTTP_404_NOT_FOUND if missing else status.HTTP_502_BAD_GATEWAY
    return HTTPException(code, str(error))


@router.get("/aws")
async def aws_status() -> AwsStatus:
    """Report whether AWS accepts the credentials."""
    return await connections.check_aws()


@router.get("/catalogs")
async def list_catalogs() -> list[CatalogInfo]:
    """List the catalogs in the configuration, without connecting to them."""
    try:
        return await connections.list_catalogs()
    except ConnectionFailedError as exc:
        raise _http_error(exc) from None


@router.get("/catalogs/{name}/namespaces")
async def list_namespaces(
    name: str, parent: Annotated[list[str] | None, Query()] = None
) -> list[list[str]]:
    """List a catalog's namespaces. Each is a list, because some catalogs nest them."""
    try:
        return await connections.list_namespaces(name, parent or ())
    except (ConnectionFailedError, NotFoundError) as exc:
        raise _http_error(exc) from None


@router.get("/catalogs/{name}/tables")
async def list_tables(name: str, namespace: Annotated[list[str], Query(min_length=1)]) -> list[str]:
    """List the names of the Iceberg tables in a namespace."""
    try:
        return await connections.list_tables(name, namespace)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise _http_error(exc) from None
