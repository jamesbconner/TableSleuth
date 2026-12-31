"""Says how much of a Parquet file can be skipped when looking for a value."""

from tablesleuth.services.skipping.steps import check_file, get_check, start

__all__ = ["check_file", "get_check", "start"]
