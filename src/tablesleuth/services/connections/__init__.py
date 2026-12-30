"""Connections to the user's Iceberg catalogs and to AWS."""

from tablesleuth.services.connections.aws import check_aws
from tablesleuth.services.connections.catalogs import (
    list_catalogs,
    list_namespaces,
    list_tables,
)
from tablesleuth.services.connections.errors import ConnectionFailedError, NotFoundError

__all__ = [
    "ConnectionFailedError",
    "NotFoundError",
    "check_aws",
    "list_catalogs",
    "list_namespaces",
    "list_tables",
]
