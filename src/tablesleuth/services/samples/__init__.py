"""Reads a few rows of a table or Parquet file, only when the user asks for them."""

from tablesleuth.services.samples.rows import texts_of
from tablesleuth.services.samples.steps import (
    SAMPLE_FILE,
    SAMPLE_TABLE,
    arguments_for,
    read_file_rows,
    read_table_rows,
)
from tablesleuth.services.samples.store import get_sample

__all__ = [
    "SAMPLE_FILE",
    "SAMPLE_TABLE",
    "arguments_for",
    "get_sample",
    "read_file_rows",
    "read_table_rows",
    "texts_of",
]
