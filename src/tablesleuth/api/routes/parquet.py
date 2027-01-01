"""Endpoint for Parquet files and folders with them."""

from typing import Annotated

from fastapi import APIRouter, Query

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import http_error
from tablesleuth.schemas.parquet import ParquetFile, ParquetFiles, ParquetFolder, ParquetPlace
from tablesleuth.schemas.tables import CatalogSource, read_source
from tablesleuth.services import library
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.parquet import places

router = APIRouter(tags=["parquet"])


@router.get("/parquet", response_model=ParquetPlace)
async def look(
    session: Session,
    path: Annotated[str, Query(min_length=1, max_length=2000)],
    row_group: Annotated[int | None, Query(ge=0, le=100_000)] = None,
    catalog: Annotated[str | None, Query(max_length=200)] = None,
    table: Annotated[int | None, Query(description="The table in the library it is from")] = None,
    deep: Annotated[
        bool, Query(description="List the Parquet files in all folders below this one")
    ] = False,
) -> ParquetFile | ParquetFolder | ParquetFiles:
    """Describe the Parquet file at a path from its footer, or list the folder."""
    try:
        source = None
        if table is not None:
            source = read_source((await library.get_table(session, table)).source)
            # Gives the database connection back while the file is read.
            await session.rollback()
        owner = source if isinstance(source, CatalogSource) else None
        return await places.look(path, row_group, catalog, owner, deep)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None
