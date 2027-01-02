"""Reads the history, schemas and files of a table, and keeps them."""

from tablesleuth.services.inspection.comparisons import (
    FileChange,
    FilesToRead,
    compare_files,
    files_to_read,
)
from tablesleuth.services.inspection.delta import vector_path
from tablesleuth.services.inspection.file_lists import (
    FilePage,
    FileQuery,
    SortColumn,
    search,
    with_addresses,
)
from tablesleuth.services.inspection.iceberg import live_files
from tablesleuth.services.inspection.preview import preview
from tablesleuth.services.inspection.recorded import recorded_by_writer
from tablesleuth.services.inspection.schemas import Column
from tablesleuth.services.inspection.steps import (
    INSPECT,
    LIST_FILES,
    READ_OLDER,
    Reporter,
    inspect,
    list_files,
    open_snapshot,
    open_snapshots,
    open_versions,
    read_all,
    read_older,
    start,
)
from tablesleuth.services.inspection.store import (
    get_columns,
    get_files,
    get_schema_changes,
    get_schema_steps,
    get_searches,
    get_snapshot,
    get_trend,
    get_version_columns,
    keep_files,
    list_inspections,
    list_snapshots,
    snapshots_in_table,
)

__all__ = [
    "INSPECT",
    "LIST_FILES",
    "READ_OLDER",
    "Column",
    "FileChange",
    "FilePage",
    "FileQuery",
    "FilesToRead",
    "Reporter",
    "SortColumn",
    "compare_files",
    "files_to_read",
    "get_columns",
    "get_files",
    "get_schema_changes",
    "get_schema_steps",
    "get_searches",
    "get_snapshot",
    "get_trend",
    "get_version_columns",
    "inspect",
    "keep_files",
    "list_files",
    "list_inspections",
    "list_snapshots",
    "live_files",
    "open_snapshot",
    "open_snapshots",
    "open_versions",
    "preview",
    "read_all",
    "read_older",
    "recorded_by_writer",
    "search",
    "snapshots_in_table",
    "start",
    "vector_path",
    "with_addresses",
]
