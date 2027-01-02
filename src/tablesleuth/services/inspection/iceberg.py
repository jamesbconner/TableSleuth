"""Reads the history and files of an Iceberg table through PyIceberg."""

from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any, Final, Literal

from pyiceberg.avro.file import AvroFile
from pyiceberg.manifest import (
    DATA_FILE_TYPE,
    MANIFEST_ENTRY_SCHEMAS,
    DataFile,
    DataFileContent,
    FileFormat,
    ManifestContent,
    ManifestEntry,
    ManifestEntryStatus,
    ManifestFile,
)
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.table.refs import SnapshotRefType
from pyiceberg.table.snapshots import Snapshot
from pyiceberg.table.sorting import SortField
from pyiceberg.table.statistics import PartitionStatisticsFile, StatisticsFile
from pyiceberg.transforms import IdentityTransform, VoidTransform
from pyiceberg.types import IcebergType

from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.findings import Manifest
from tablesleuth.services.inspection import iceberg_columns
from tablesleuth.services.inspection.column_searches import ColumnSearches, find_searches
from tablesleuth.services.inspection.facts import (
    Details,
    History,
    Ref,
    SchemaFacts,
    SnapshotFacts,
    StatisticsFact,
    Totals,
    without_secrets,
)
from tablesleuth.services.inspection.iceberg_columns import Columns, ManifestColumns
from tablesleuth.services.tables import summary_total

_V3_FIELDS: Final = [field.name for field in DATA_FILE_TYPE[3].fields]


def _snapshot(snapshot: Snapshot) -> SnapshotFacts:
    summary = dict(snapshot.summary.additional_properties) if snapshot.summary else {}
    delete_files = summary_total(summary, "delete-files")
    stored = summary_total(summary, "records")
    parent = snapshot.parent_snapshot_id
    return SnapshotFacts(
        snapshot_id=str(snapshot.snapshot_id),
        parent_id=str(parent) if parent is not None else None,
        committed_at=datetime.fromtimestamp(snapshot.timestamp_ms / 1000, UTC),
        operation=snapshot.summary.operation.value if snapshot.summary else None,
        schema_id=snapshot.schema_id,
        totals="known",
        # Writers can add entries of their own.
        summary=without_secrets(summary),
        numbers=Totals(
            data_files=summary_total(summary, "data-files"),
            delete_files=delete_files,
            bytes=summary_total(summary, "files-size"),
            stored_rows=stored,
            # Deletes can overlap, so with them only reading the data gives the number.
            rows=stored if delete_files == 0 else None,
        ),
    )


def _fields(schema: Schema) -> list[dict[str, Any]]:
    return list(schema.model_dump(mode="json", by_alias=True)["fields"])


def read_current(table: Table) -> tuple[datetime | None, list[dict[str, Any]]]:
    """Return when the current snapshot was written, if there is one, and the table's columns."""
    current = table.current_snapshot()
    return _snapshot(current).committed_at if current else None, _fields(table.schema())


def read_history(table: Table) -> History:
    """Return the snapshots and schemas in a table's metadata, which is already loaded."""
    current = table.current_snapshot()
    return History(
        snapshots=[_snapshot(each) for each in table.snapshots()],
        schemas=[
            SchemaFacts(schema_id, _fields(schema)) for schema_id, schema in table.schemas().items()
        ],
        current=str(current.snapshot_id) if current else None,
        present=[str(each.snapshot_id) for each in table.snapshots()],
        unavailable=[],
    )


def _transformed(field: PartitionField | SortField, schema: Schema) -> str:
    """Write a transform of a column as in SQL, such as ``bucket(4, id)``."""
    column = schema.find_column_name(field.source_id) or "unknown column"
    transform = field.transform
    if isinstance(transform, IdentityTransform):
        return column
    name, _, size = str(transform).rstrip("]").partition("[")
    return f"{name}({size}, {column})" if size else f"{name}({column})"


def _statistics(
    table: Table,
) -> list[
    tuple[Literal["columns", "partitions"], Sequence[StatisticsFile | PartitionStatisticsFile]]
]:
    metadata = table.metadata
    return [("columns", metadata.statistics), ("partitions", metadata.partition_statistics)]


def read_details(table: Table) -> Details:
    """Return the branches, properties and layout in a table's metadata."""
    schema = table.schema()
    return Details(
        schema_id=schema.schema_id,
        refs=[
            Ref(
                name=name,
                kind="tag" if ref.snapshot_ref_type is SnapshotRefType.TAG else "branch",
                snapshot_id=str(ref.snapshot_id),
                max_age_ms=ref.max_ref_age_ms,
                min_snapshots=ref.min_snapshots_to_keep,
                max_snapshot_age_ms=ref.max_snapshot_age_ms,
            )
            for name, ref in sorted(table.refs().items())
        ],
        properties=without_secrets(table.properties),
        # Format v1 keeps a dropped partition field as void.
        partitioned_by=[
            _transformed(field, schema)
            for field in table.spec().fields
            if not isinstance(field.transform, VoidTransform)
        ],
        sorted_by=[
            f"{_transformed(field, schema)} {field.direction.value}"
            for field in table.sort_order().fields
        ],
        statistics=[
            StatisticsFact(kind, str(each.snapshot_id), each.file_size_in_bytes)
            for kind, files in _statistics(table)
            for each in files
        ],
    )


def list_manifests(table: Table, snapshot_id: str) -> list[ManifestFile]:
    """Return the files that list a snapshot's files.

    Raises:
        NotFoundError: The table doesn't have this snapshot any more.
    """
    snapshot = table.snapshot_by_id(int(snapshot_id))
    if snapshot is None:
        raise NotFoundError("The table no longer has this snapshot")
    return snapshot.manifests(table.io)


def manifest_sizes(table: Table, snapshot_id: str) -> list[Manifest]:
    """Return the size of each manifest of a snapshot, and what kind it is."""
    return [
        Manifest(
            "data" if each.content == ManifestContent.DATA else "deletes",
            each.partition_spec_id,
            each.manifest_length,
        )
        for each in list_manifests(table, snapshot_id)
    ]


def _content(file: DataFile) -> str:
    if file.content == DataFileContent.DATA:
        return "data"
    if file.content == DataFileContent.EQUALITY_DELETES:
        return "equality deletes"
    # Iceberg v3 keeps these in Puffin files. Its other position deletes are ordinary data files.
    return "deletion vector" if file.file_format == FileFormat.PUFFIN else "position deletes"


def _partition(
    file: DataFile, spec: PartitionSpec, types: dict[int, IcebergType]
) -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for position, field in enumerate(spec.fields):
        value = file.partition[position]
        found[field.name] = (
            field.transform.to_human_string(types[field.source_id], value)
            if value is not None
            else None
        )
    return found


def _value(file: DataFile, name: str) -> Any:
    """Return a field that only v3 has. PyIceberg has no property for these."""
    return file[_V3_FIELDS.index(name)]


def live_files(table: Table, manifest: ManifestFile) -> Iterator[DataFile]:
    """Read the files that a manifest lists, without those it says were removed.

    Every field that v3 has is read. PyIceberg's own ``fetch_manifest_entry`` leaves out what v2
    doesn't have. The fields that both have are in the same places, and are empty in older
    manifests that lack them.
    """
    with AvroFile[ManifestEntry](
        table.io.new_input(manifest.manifest_path),
        MANIFEST_ENTRY_SCHEMAS[3],
        read_types={-1: ManifestEntry, 2: DataFile},
        read_enums={0: ManifestEntryStatus, 101: FileFormat, 134: DataFileContent},
    ) as entries:
        for entry in entries:
            if entry.status != ManifestEntryStatus.DELETED:
                yield entry.data_file


def choose_columns(table: Table, snapshot_id: str, manifests: Sequence[ManifestFile]) -> Columns:
    """Return the columns of a snapshot to read from its manifests."""
    snapshot = table.snapshot_by_id(int(snapshot_id))
    number = snapshot.schema_id if snapshot else None
    return iceberg_columns.choose_columns(
        table.schema() if number is None else table.schemas().get(number, table.schema()),
        manifests,
    )


def read_manifest(
    table: Table, manifest: ManifestFile, columns: Columns
) -> tuple[list[dict[str, Any]], ManifestColumns]:
    """Return the live files that one manifest lists, and what it says about some columns.

    The files are rows of ``facts.FILES``.
    """
    spec = table.specs()[manifest.partition_spec_id]
    # From every schema, because a table can be partitioned by a column that was dropped later.
    types = {
        field_id: schema.find_type(field_id)
        for schema in table.schemas().values()
        for field_id in schema.field_ids
    }
    files = list(live_files(table, manifest))
    rows = [
        {
            "content": _content(file),
            "path": file.file_path,
            "inline_id": None,
            "applies_to": _value(file, "referenced_data_file"),
            "format": file.file_format.value,
            "partition": _partition(file, spec, types),
            "spec_id": manifest.partition_spec_id,
            "rows": file.record_count,
            # A deletion vector can share its file with others.
            "bytes": _value(file, "content_size_in_bytes") or file.file_size_in_bytes,
        }
        for file in files
    ]
    return rows, iceberg_columns.read_columns(table, manifest, files, columns)


def find_column_searches(found: Sequence[ManifestColumns], columns: Columns) -> ColumnSearches:
    """Say what searches have to open, from what every manifest says."""
    if not found:
        return ColumnSearches(0, 0, [])
    every = iceberg_columns.join_columns(found, columns)
    return find_searches(every.columns, every.sizes, every.specs, every.left_out)
