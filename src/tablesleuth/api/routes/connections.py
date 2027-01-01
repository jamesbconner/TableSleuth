"""Endpoints for the user's catalogs, AWS and local folders."""

from typing import Annotated

from fastapi import APIRouter, Query

from tablesleuth.api.errors import http_error
from tablesleuth.schemas.connections import (
    AwsStatus,
    CatalogInfo,
    CatalogTable,
    HiveTable,
    LocalStatus,
)
from tablesleuth.services import connections
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError

router = APIRouter(tags=["connections"])


@router.get("/aws")
async def aws_status() -> AwsStatus:
    """Report whether AWS accepts the credentials."""
    return await connections.check_aws()


@router.get("/local-folders")
async def local_status() -> LocalStatus:
    """Report whether the local folders with tables can be read."""
    return await connections.check_local()


@router.get("/catalogs")
async def list_catalogs() -> list[CatalogInfo]:
    """List the catalogs in the configuration, without connecting to them."""
    try:
        return await connections.list_catalogs()
    except ConnectionFailedError as exc:
        raise http_error(exc) from None


@router.get("/catalogs/{name}/namespaces")
async def list_namespaces(
    name: str, parent: Annotated[list[str] | None, Query()] = None
) -> list[list[str]]:
    """List a catalog's namespaces. Each is a list, because some catalogs nest them."""
    try:
        return await connections.list_namespaces(name, parent or ())
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.get("/catalogs/{name}/tables")
async def list_tables(
    name: str, namespace: Annotated[list[str], Query(min_length=1)]
) -> list[CatalogTable]:
    """List the Iceberg and Delta tables in a namespace. Only Glue can have Delta tables."""
    try:
        return await connections.list_tables(name, namespace)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.get("/catalogs/{name}/hive-tables")
async def list_hive_tables(
    name: str, namespace: Annotated[list[str], Query(min_length=1)]
) -> list[HiveTable]:
    """List the tables of a namespace in Glue that are only folders of Parquet files."""
    try:
        return await connections.list_hive_tables(name, namespace)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None
