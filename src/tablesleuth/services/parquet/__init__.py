"""Finds Parquet files outside of Iceberg and Delta tables, and describes them."""

from tablesleuth.services.parquet.places import look

__all__ = ["look"]
