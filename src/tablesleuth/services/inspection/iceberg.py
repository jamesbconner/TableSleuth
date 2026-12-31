"""Reads the history and files of an Iceberg table through PyIceberg."""

from datetime import UTC, datetime
from typing import Any

from pyiceberg.manifest import DataFile, DataFileContent, FileFormat, ManifestFile
from pyiceberg.partitioning import PartitionSpec
from pyiceberg.table import Table
from pyiceberg.table.snapshots import Snapshot
from pyiceberg.types import IcebergType

from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.inspection.facts import History, SchemaFacts, SnapshotFacts, Totals
from tablesleuth.services.tables import summary_total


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
        summary=summary,
        numbers=Totals(
            data_files=summary_total(summary, "data-files"),
            delete_files=delete_files,
            bytes=summary_total(summary, "files-size"),
            stored_rows=stored,
            # Deletes can overlap, so with them only reading the data gives the number.
            rows=stored if delete_files == 0 else None,
        ),
    )


def read_history(table: Table) -> History:
    """Return the snapshots and schemas in a table's metadata, which is already loaded."""
    current = table.current_snapshot()
    return History(
        snapshots=[_snapshot(each) for each in table.snapshots()],
        schemas=[
            SchemaFacts(schema_id, schema.model_dump(mode="json", by_alias=True)["fields"])
            for schema_id, schema in table.schemas().items()
        ],
        current=str(current.snapshot_id) if current else None,
        present=[str(each.snapshot_id) for each in table.snapshots()],
        unavailable=[],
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


def read_manifest(table: Table, manifest: ManifestFile) -> list[dict[str, Any]]:
    """Return the live files that one manifest lists, as rows of ``facts.FILES``."""
    spec = table.specs()[manifest.partition_spec_id]
    # From every schema, because a table can be partitioned by a column that was dropped later.
    types = {
        field_id: schema.find_type(field_id)
        for schema in table.schemas().values()
        for field_id in schema.field_ids
    }
    return [
        {
            "content": _content(file),
            "path": file.file_path,
            "applies_to": None,
            "format": file.file_format.value,
            "partition": _partition(file, spec, types),
            "spec_id": manifest.partition_spec_id,
            "rows": file.record_count,
            "bytes": file.file_size_in_bytes,
        }
        for file in (entry.data_file for entry in manifest.fetch_manifest_entry(table.io))
    ]
