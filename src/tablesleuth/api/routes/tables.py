"""Endpoints for the library of tables."""

import asyncio
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from tablesleuth.api.dependencies import Session
from tablesleuth.api.errors import QUEUE_UNAVAILABLE, http_error
from tablesleuth.db import BackgroundTask, Inspection, Snapshot, TrackedTable
from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.inspections import (
    SNAPSHOT_ID,
    ColumnInfo,
    ColumnSearches,
    ComparisonSearch,
    FileComparison,
    FileSearch,
    FilesOfSnapshot,
    InspectionInfo,
    SchemaChange,
    SchemaStep,
    SnapshotDetails,
    SnapshotInfo,
    SnapshotPage,
    SnapshotSchema,
    TableComparison,
    TableDetails,
    TablePreview,
    TableSchema,
    Trend,
    TrendPoint,
)
from tablesleuth.schemas.row_changes import RowsToRead
from tablesleuth.schemas.tables import (
    CatalogChoice,
    LibraryTable,
    TableChanges,
    TablesBelow,
    TableSource,
)
from tablesleuth.schemas.task import TaskSummary
from tablesleuth.services import inspection, library, row_changes
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.library import AlreadyAddedError, DifferentTableError
from tablesleuth.services.tasks import QueueUnavailableError

router = APIRouter(prefix="/tables", tags=["tables"])

SnapshotId = Annotated[str, Path(pattern=SNAPSHOT_ID)]
SnapshotQuery = Annotated[str, Query(pattern=SNAPSHOT_ID)]


@router.get("", response_model=list[LibraryTable])
async def list_tables(session: Session) -> Sequence[TrackedTable]:
    """List every table in the library, by name."""
    return await library.list_tables(session)


@router.post("", response_model=LibraryTable, status_code=status.HTTP_201_CREATED)
async def add_table(session: Session, source: TableSource) -> TrackedTable:
    """Check a table, add it to the library and start its first inspection."""
    try:
        table = await library.add_table(session, source)
    except AlreadyAddedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None
    if table.report["result"] != "unreadable":
        # The table is added either way, and the failed task says what happened.
        with suppress(QueueUnavailableError):
            await inspection.start(session, table.id)
    return table


@router.post("/preview")
async def preview_table(source: TableSource) -> TablePreview:
    """Describe a table without adding it. Nothing is stored."""
    try:
        return await inspection.preview(source)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.get("/below")
async def find_tables(
    session: Session, path: Annotated[str, Query(min_length=1, max_length=2000)]
) -> TablesBelow:
    """Find the Iceberg and Delta tables in a folder, and in all folders in it."""
    try:
        return await library.find_tables(session, path)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.get("/{table_id}", response_model=LibraryTable)
async def get_table(session: Session, table_id: int) -> TrackedTable:
    """Return one table with the report of its last check."""
    try:
        return await library.get_table(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.post(
    "/{table_id}/inspections", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED
)
async def start_inspection(session: Session, table_id: int) -> BackgroundTask:
    """Start an inspection, or return the one that is active for this table."""
    try:
        return await inspection.start(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.post(
    "/{table_id}/older-versions", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED
)
async def read_older_versions(session: Session, table_id: int) -> BackgroundTask:
    """Read the totals of the next 100 Delta versions that have none yet, in the background."""
    try:
        return await inspection.start(session, table_id, inspection.READ_OLDER)
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/{table_id}/inspections", response_model=list[InspectionInfo])
async def list_inspections(
    session: Session, table_id: int, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> Sequence[Inspection]:
    """List the newest finished inspections first. One that failed is only a failed task."""
    try:
        return await inspection.list_inspections(session, table_id, limit)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.get("/{table_id}/snapshots")
async def list_snapshots(
    session: Session,
    table_id: int,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SnapshotPage:
    """List the snapshots that inspections found, also those that the table has dropped since."""
    try:
        total, unread, found = await inspection.list_snapshots(session, table_id, limit, offset)
    except NotFoundError as exc:
        raise http_error(exc) from None
    return SnapshotPage(
        total=total, unread=unread, snapshots=[SnapshotInfo.model_validate(each) for each in found]
    )


@router.get("/{table_id}/trend")
async def get_trend(session: Session, table_id: int) -> Trend:
    """Return how a table's size, rows and files changed, without its other branches."""
    try:
        total, found = await inspection.get_trend(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    return Trend(total=total, points=[TrendPoint.model_validate(each) for each in found])


@router.get("/{table_id}/details")
async def get_details(session: Session, table_id: int) -> TableDetails | None:
    """Return a table's branches, properties and layout, or nothing before its first inspection."""
    try:
        table = await library.get_table(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    return TableDetails.model_validate(table.details) if table.details else None


@router.get("/{table_id}/schema")
async def get_schema(session: Session, table_id: int) -> TableSchema:
    """Return a table's columns, and how they changed in the versions that lead to this one."""
    try:
        steps = await inspection.get_schema_steps(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    return TableSchema(
        columns=[ColumnInfo.model_validate(each) for each in steps[-1].columns] if steps else [],
        steps=[SchemaStep.model_validate(each) for each in reversed(steps)],
    )


@router.get("/{table_id}/snapshots/{snapshot_id}")
async def get_snapshot(session: Session, table_id: int, snapshot_id: SnapshotId) -> SnapshotDetails:
    """Return what the writer of a snapshot recorded. ``current`` is the current snapshot."""
    try:
        found = await inspection.get_snapshot(session, table_id, snapshot_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    written_by, recorded = inspection.recorded_by_writer(found.summary)
    return SnapshotDetails(
        snapshot=SnapshotInfo.model_validate(found), written_by=written_by, recorded=recorded
    )


@router.get("/{table_id}/snapshots/{snapshot_id}/schema")
async def get_snapshot_schema(
    session: Session, table_id: int, snapshot_id: SnapshotId
) -> SnapshotSchema:
    """Return the columns that a snapshot has. ``current`` is the current snapshot."""
    try:
        found = await inspection.get_snapshot(session, table_id, snapshot_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    columns = await inspection.get_version_columns(session, found)
    return SnapshotSchema(
        snapshot=SnapshotInfo.model_validate(found),
        columns=None if columns is None else [ColumnInfo.model_validate(each) for each in columns],
    )


@router.get("/{table_id}/snapshots/{snapshot_id}/searches")
async def get_searches(
    session: Session, table_id: int, snapshot_id: SnapshotId
) -> ColumnSearches | None:
    """Say for each column how many files a search for one value has to open.

    Empty until the files of the snapshot are listed. ``current`` is the current snapshot.
    """
    try:
        found = await inspection.get_snapshot(session, table_id, snapshot_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    searches = await inspection.get_searches(session, found)
    return None if searches is None else ColumnSearches.model_validate(searches)


@router.get("/{table_id}/snapshots/{snapshot_id}/files")
async def list_files(
    session: Session,
    table_id: int,
    snapshot_id: SnapshotId,
    query: Annotated[FileSearch, Query()],
) -> FilesOfSnapshot:
    """List the files of a snapshot, if they are stored. ``current`` is the current snapshot."""
    try:
        table = await library.get_table(session, table_id)
        snapshot = await inspection.get_snapshot(session, table_id, snapshot_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
    data = await inspection.get_files(session, snapshot)
    if data is None:
        page = inspection.FilePage(contents={}, sizes=[], total=0, bytes=0, files=[])
    else:
        wanted = inspection.FileQuery(**query.model_dump())
        page = await asyncio.to_thread(inspection.search, data, wanted)
        inspection.with_addresses(page.files, table.report)
    return FilesOfSnapshot(
        snapshot=SnapshotInfo.model_validate(snapshot), stored=data is not None, **asdict(page)
    )


@router.post(
    "/{table_id}/snapshots/{snapshot_id}/files",
    response_model=TaskSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_listing_files(
    session: Session, table_id: int, snapshot_id: SnapshotId
) -> BackgroundTask:
    """List the files of a snapshot in the background, and store them."""
    try:
        snapshot = await inspection.get_snapshot(session, table_id, snapshot_id)
        return await inspection.start(
            session, table_id, inspection.LIST_FILES, snapshot_id=snapshot.snapshot_id
        )
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


async def _two_snapshots(session: Session, table_id: int, *ids: str) -> list[Snapshot]:
    try:
        return [await inspection.get_snapshot(session, table_id, each) for each in ids]
    except NotFoundError as exc:
        raise http_error(exc) from None


async def _shared_columns(session: Session, before: Snapshot, after: Snapshot) -> list[str]:
    old, new = [await inspection.get_columns(session, each) for each in (before, after)]
    names = {each.name for each in old}
    return [each.name for each in new if each.name in names]


@router.get("/{table_id}/comparison")
async def compare(
    session: Session, table_id: int, query: Annotated[ComparisonSearch, Query()]
) -> TableComparison:
    """Compare two snapshots, and their files if those of both are stored."""
    before, after = await _two_snapshots(session, table_id, query.before, query.after)
    changes = await inspection.get_schema_changes(session, before, after)
    old, new = [await inspection.get_files(session, each) for each in (before, after)]
    files = to_read = None
    if old is not None and new is not None:
        found = await asyncio.to_thread(inspection.files_to_read, old, new, changes)
        to_read = RowsToRead(
            files=found.files,
            bytes=found.bytes,
            every_file=found.before is None,
            times=row_changes.TIMES,
            columns=await _shared_columns(session, before, after),
        )
        files = await asyncio.to_thread(
            inspection.compare_files, old, new, query.change, query.limit, query.offset
        )
        table = await library.get_table(session, table_id)
        inspection.with_addresses(files.files, table.report)
    return TableComparison(
        before=SnapshotInfo.model_validate(before),
        after=SnapshotInfo.model_validate(after),
        not_listed=[
            each.snapshot_id for each, data in ((before, old), (after, new)) if data is None
        ],
        files=None if files is None else FileComparison.model_validate(files),
        rows_to_read=to_read,
        schema_changes=None
        if changes is None
        else [SchemaChange.model_validate(each) for each in changes],
    )


@router.post(
    "/{table_id}/comparison",
    response_model=list[TaskSummary],
    status_code=status.HTTP_202_ACCEPTED,
)
async def prepare_comparison(
    session: Session, table_id: int, before: SnapshotQuery, after: SnapshotQuery
) -> list[BackgroundTask]:
    """List the files that a comparison needs in the background, where they are not stored."""
    found = await _two_snapshots(session, table_id, before, after)
    # Ids, because each task that is started ends the session's transaction.
    missing = [each.snapshot_id for each in await inspection.keep_files(session, found)]
    try:
        return [
            await inspection.start(session, table_id, inspection.LIST_FILES, snapshot_id=each)
            for each in dict.fromkeys(missing)
        ]
    except NotFoundError as exc:
        raise http_error(exc) from None
    except QueueUnavailableError:
        raise QUEUE_UNAVAILABLE from None


@router.get("/{table_id}/maintenance")
async def get_maintenance(session: Session, table_id: int) -> MaintenanceStatus:
    """Return how AWS's maintenance is going, for a table in S3 Tables."""
    try:
        return await library.maintenance(session, table_id)
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.patch("/{table_id}", response_model=LibraryTable)
async def rename_table(session: Session, table_id: int, changes: TableChanges) -> TrackedTable:
    """Change the name a table has in the library."""
    try:
        return await library.rename_table(session, table_id, changes.name)
    except NotFoundError as exc:
        raise http_error(exc) from None


@router.put("/{table_id}/catalog", response_model=LibraryTable)
async def move_table(session: Session, table_id: int, choice: CatalogChoice) -> TrackedTable:
    """Read a table from another catalog, if that has the same table. Its history is kept."""
    try:
        return await library.move_table(session, table_id, choice.catalog)
    except (AlreadyAddedError, DifferentTableError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except (ConnectionFailedError, NotFoundError) as exc:
        raise http_error(exc) from None


@router.delete("/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_table(session: Session, table_id: int) -> None:
    """Take a table out of the library. The table itself is not touched."""
    try:
        await library.remove_table(session, table_id)
    except NotFoundError as exc:
        raise http_error(exc) from None
