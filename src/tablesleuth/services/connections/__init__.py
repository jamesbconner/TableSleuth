"""Connections to the user's Iceberg catalogs, to AWS and to local folders."""

from tablesleuth.services.connections.aws import check_aws
from tablesleuth.services.connections.catalogs import (
    list_catalogs,
    list_hive_tables,
    list_namespaces,
    list_tables,
)
from tablesleuth.services.connections.errors import ConnectionFailedError, NotFoundError
from tablesleuth.services.connections.local import check_local
from tablesleuth.services.connections.s3tables import get_maintenance

__all__ = [
    "ConnectionFailedError",
    "NotFoundError",
    "check_aws",
    "check_local",
    "get_maintenance",
    "list_catalogs",
    "list_hive_tables",
    "list_namespaces",
    "list_tables",
]
