"""Custom exceptions for Table Sleuth."""

from __future__ import annotations


class TableSleuthError(Exception):
    """Base exception for all Table Sleuth errors."""

    pass


class IcebergError(TableSleuthError):
    """Base exception for Iceberg-related errors."""

    pass


class TableLoadError(IcebergError):
    """Error loading Iceberg table.

    Raised when:
    - Metadata file cannot be found or read
    - Catalog cannot be loaded
    - Table identifier is invalid
    - Unsupported Iceberg format version
    """

    pass


class QueryExecutionError(IcebergError):
    """Error executing query.

    Raised when:
    - Invalid SQL syntax
    - Table not found in catalog
    - Query engine failure
    - Query timeout
    - Insufficient permissions
    """

    pass


class SnapshotNotFoundError(IcebergError):
    """Error when snapshot cannot be found.

    Raised when:
    - Snapshot ID does not exist in table
    - Snapshot has been expired/deleted
    """

    pass


class MetadataError(IcebergError):
    """Error reading or parsing Iceberg metadata.

    Raised when:
    - Metadata file is corrupted
    - Metadata format is invalid
    - Required metadata fields are missing
    """

    pass
