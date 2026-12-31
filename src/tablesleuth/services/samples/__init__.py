"""Reads a few rows of a table or Parquet file, only when the user asks for them."""

from tablesleuth.services.samples.steps import (
    SAMPLE_FILE,
    SAMPLE_TABLE,
    read_file_rows,
    read_table_rows,
    start_file,
)
from tablesleuth.services.samples.store import get_sample

__all__ = [
    "SAMPLE_FILE",
    "SAMPLE_TABLE",
    "get_sample",
    "read_file_rows",
    "read_table_rows",
    "start_file",
]
