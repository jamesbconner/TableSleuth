"""Builds one Iceberg and one Delta table with very many files, whose data doesn't exist.

TableSleuth only reads what tables say about themselves for an inspection, so that is all there is.
``run.py`` starts this in the backend's image:

    python build.py FOLDER COMMITS FILES_IN_EACH
"""

import json
import random
import struct
import sys
import uuid
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from deltalake import DeltaTable
from pyiceberg.io.pyarrow import PyArrowFileIO
from pyiceberg.manifest import (
    DataFile,
    DataFileContent,
    FileFormat,
    ManifestContent,
    ManifestEntry,
    ManifestEntryStatus,
    ManifestFile,
    ManifestWriterV2,
    write_manifest_list,
)
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import IdentityTransform
from pyiceberg.typedef import Record
from pyiceberg.types import LongType, NestedField, StringType

# Where the application finds the folder.
LOCATION = "/tables/iceberg_large"
COLUMNS = range(1, 21)
SCHEMA = Schema(
    *(
        NestedField(each, f"c{each}", LongType() if each % 2 else StringType(), required=False)
        for each in COLUMNS
    )
)
SPEC = PartitionSpec(PartitionField(2, 1000, IdentityTransform(), "c2"))
START_MS = 1767000000000
# One in ten commits also deletes rows.
DELETES_EVERY = 10


class _DeleteWriter(ManifestWriterV2):
    def content(self) -> ManifestContent:
        return ManifestContent.DELETES

    @property
    def _meta(self) -> dict[str, str]:
        return {**super()._meta, "content": "deletes"}


def _name(chosen: random.Random) -> str:
    # Random, because real names are, and they decide how well a list can be compressed.
    return str(uuid.UUID(int=chosen.getrandbits(128), version=4))


def _file(chosen: random.Random, number: int, content: DataFileContent) -> DataFile:
    limit = struct.pack("<q", number)
    numbers = {each: limit for each in COLUMNS if each % 2}
    return DataFile.from_args(
        content=content,
        file_path=f"{LOCATION}/data/c2=d{number}/{_name(chosen)}.parquet",
        file_format=FileFormat.PARQUET,
        partition=Record(f"d{number}"),
        record_count=1000,
        file_size_in_bytes=chosen.randrange(1_000_000, 200_000_000),
        column_sizes=dict.fromkeys(COLUMNS, 1000),
        value_counts=dict.fromkeys(COLUMNS, 1000),
        null_value_counts=dict.fromkeys(COLUMNS, 0),
        nan_value_counts={},
        lower_bounds=numbers,
        upper_bounds=numbers,
        key_metadata=None,
        split_offsets=[4],
        equality_ids=None,
        sort_order_id=0,
        spec_id=0,
    )


def _write_manifests(folder: Path, files: int, commit: int) -> list[ManifestFile]:
    chosen, io = random.Random(commit), PyArrowFileIO()
    kinds = [(ManifestWriterV2, DataFileContent.DATA)]
    if commit % DELETES_EVERY == 0:
        kinds.append((_DeleteWriter, DataFileContent.POSITION_DELETES))
    written = []
    for writer_class, content in kinds:
        name = f"metadata/{content.name.lower()}-{commit:05d}.avro"
        writer = writer_class(SPEC, SCHEMA, io.new_output(str(folder / name)), commit, "deflate")
        with writer:
            for number in range(files):
                writer.add_entry(
                    ManifestEntry.from_args(
                        status=ManifestEntryStatus.ADDED,
                        snapshot_id=commit,
                        sequence_number=commit,
                        file_sequence_number=commit,
                        data_file=_file(chosen, number, content),
                    )
                )
        manifest = writer.to_manifest_file()
        # Its path, and its own and its oldest file's sequence number, which have no setters.
        manifest[0], manifest[4], manifest[5] = f"{LOCATION}/{name}", commit, commit
        written.append(manifest)
    return written


_all: list[list[ManifestFile]] = []


def _keep(manifests: list[list[ManifestFile]]) -> None:
    _all.extend(manifests)


def _write_list(folder: Path, commit: int) -> None:
    output = PyArrowFileIO().new_output(str(folder / f"metadata/snap-{commit}.avro"))
    with write_manifest_list(2, output, commit, commit - 1 or None, commit, "deflate") as writer:
        writer.add_manifests([each for added in _all[:commit] for each in added])


def iceberg(folder: Path, commits: int, files: int) -> None:
    """Build a table where no manifests were ever merged, which is the worst case."""
    (folder / "metadata").mkdir(parents=True)
    numbers = range(1, commits + 1)
    with ProcessPoolExecutor() as pool:
        written = list(pool.map(partial(_write_manifests, folder, files), numbers, chunksize=10))
    with ProcessPoolExecutor(initializer=_keep, initargs=(written,)) as pool:
        list(pool.map(partial(_write_list, folder), numbers, chunksize=5))
    snapshots = []
    for commit in numbers:
        deletes = commit // DELETES_EVERY * files
        snapshots.append(
            {
                "snapshot-id": commit,
                **({"parent-snapshot-id": commit - 1} if commit > 1 else {}),
                "sequence-number": commit,
                "timestamp-ms": START_MS + commit * 60_000,
                "manifest-list": f"{LOCATION}/metadata/snap-{commit}.avro",
                "schema-id": 0,
                "summary": {
                    "operation": "overwrite" if commit % DELETES_EVERY == 0 else "append",
                    "added-data-files": str(files),
                    "total-data-files": str(commit * files),
                    "total-delete-files": str(deletes),
                    "total-records": str(commit * files * 1000),
                    "total-files-size": str(commit * files * 100_000_000),
                },
            }
        )
    metadata = {
        "format-version": 2,
        "table-uuid": "0b6e3a0e-0000-4000-8000-000000000002",
        "location": LOCATION,
        "last-sequence-number": commits,
        "last-updated-ms": snapshots[-1]["timestamp-ms"],
        "last-column-id": len(COLUMNS),
        "current-schema-id": 0,
        "schemas": [SCHEMA.model_dump(mode="json", by_alias=True)],
        "default-spec-id": 0,
        "partition-specs": [SPEC.model_dump(mode="json", by_alias=True)],
        "last-partition-id": 1000,
        "default-sort-order-id": 0,
        "sort-orders": [{"order-id": 0, "fields": []}],
        "properties": {},
        "current-snapshot-id": commits,
        "refs": {"main": {"snapshot-id": commits, "type": "branch"}},
        "snapshots": snapshots,
        "snapshot-log": [
            {"snapshot-id": each["snapshot-id"], "timestamp-ms": each["timestamp-ms"]}
            for each in snapshots
        ],
        "metadata-log": [],
    }
    (folder / "metadata/v1.metadata.json").write_text(json.dumps(metadata), encoding="utf-8")


def _limits(value: int) -> dict[str, int]:
    return {f"c{each}": value for each in COLUMNS if each % 2}


def _delta_file(chosen: random.Random, number: int, written_at: int) -> dict[str, object]:
    statistics = {
        "numRecords": 1000,
        "minValues": _limits(number),
        "maxValues": _limits(number + 1),
        "nullCount": {f"c{each}": 0 for each in COLUMNS if each != 2},
    }
    return {
        "add": {
            "path": f"c2=d{number}/part-{number:05d}-{_name(chosen)}.c000.snappy.parquet",
            "partitionValues": {"c2": f"d{number}"},
            "size": chosen.randrange(1_000_000, 200_000_000),
            "modificationTime": written_at,
            "dataChange": True,
            "stats": json.dumps(statistics),
        }
    }


def delta(folder: Path, commits: int, files: int) -> None:
    """Build a table with a checkpoint after every hundred versions."""
    log = folder / "_delta_log"
    log.mkdir(parents=True)
    chosen = random.Random(0)
    fields = [
        {
            "name": f"c{each}",
            "type": "long" if each % 2 else "string",
            "nullable": True,
            "metadata": {},
        }
        for each in COLUMNS
    ]
    metadata = {
        "id": "0b6e3a0e-0000-4000-8000-000000000001",
        "format": {"provider": "parquet", "options": {}},
        "schemaString": json.dumps({"type": "struct", "fields": fields}),
        "partitionColumns": ["c2"],
        "configuration": {},
        "createdTime": START_MS,
    }
    for version in range(commits + 1):
        written_at = START_MS + version * 60_000
        actions: list[dict[str, object]] = [
            {"commitInfo": {"timestamp": written_at, "operation": "WRITE"}}
        ]
        if version == 0:
            actions += [
                {"protocol": {"minReaderVersion": 1, "minWriterVersion": 2}},
                {"metaData": metadata},
            ]
        else:
            actions += [_delta_file(chosen, number, written_at) for number in range(files)]
        text = "\n".join(json.dumps(each) for each in actions)
        (log / f"{version:020d}.json").write_text(text, encoding="utf-8")
        if version and version % 100 == 0:
            DeltaTable(folder).create_checkpoint()


if __name__ == "__main__":
    target, commit_count, file_count = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    iceberg(target / "iceberg_large", commit_count, file_count)
    delta(target / "delta_large", commit_count, file_count)
