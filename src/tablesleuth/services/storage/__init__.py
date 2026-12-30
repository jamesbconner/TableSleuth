"""Read-only access to tables in local folders and on S3."""

from tablesleuth.services.storage.iceberg_io import ReadOnlyFileIO, open_iceberg_metadata
from tablesleuth.services.storage.paths import LocationError, LocationRules, rules

__all__ = [
    "LocationError",
    "LocationRules",
    "ReadOnlyFileIO",
    "open_iceberg_metadata",
    "rules",
]
