"""Gives the user a copy of what the application knows, to keep or to take elsewhere."""

from tablesleuth.services.export.archive import CopyFailedError, open_copy

__all__ = ["CopyFailedError", "open_copy"]
