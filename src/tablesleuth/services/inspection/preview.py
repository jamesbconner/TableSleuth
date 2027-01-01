"""Shows what a table is before it is added to the library. Nothing is stored."""

from datetime import datetime

from tablesleuth.schemas.inspections import ColumnInfo, TablePreview
from tablesleuth.schemas.tables import CatalogSource, PathSource
from tablesleuth.services.connections.run import call
from tablesleuth.services.inspection import delta, iceberg
from tablesleuth.services.inspection.schemas import Fields, list_columns
from tablesleuth.services.tables import OpenDelta, OpenTable, open_table


def _current(opened: OpenTable) -> tuple[datetime | None, Fields]:
    """Return when the current version was written, and its columns."""
    if opened.table is None:
        return None, []
    if isinstance(opened.table, OpenDelta):
        return delta.read_current(opened.table)
    return iceberg.read_current(opened.table)


async def preview(source: CatalogSource | PathSource) -> TablePreview:
    """Open a table and describe it.

    Raises:
        ConnectionFailedError: The catalog or storage can't be used.
        NotFoundError: There is no such table.
    """
    opened = await open_table(source)
    # Reads a file of a Delta table's log, so this can take a while too.
    changed_at, fields = await call("Preview of a table", lambda: _current(opened))
    return TablePreview(
        report=opened.report,
        changed_at=changed_at,
        columns=[ColumnInfo.model_validate(each) for each in list_columns(fields)],
    )
