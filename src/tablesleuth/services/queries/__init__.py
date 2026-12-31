"""Reads rows with DuckDB, for samples and profiles."""

from tablesleuth.services.queries.duck import Scan, quote_name, run, shorten
from tablesleuth.services.queries.subjects import (
    TooLongError,
    open_scan,
    scan_file_of,
    scan_table_of,
    start_file,
)

__all__ = [
    "Scan",
    "TooLongError",
    "open_scan",
    "quote_name",
    "run",
    "scan_file_of",
    "scan_table_of",
    "shorten",
    "start_file",
]
