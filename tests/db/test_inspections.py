"""Inspects the test tables, and compares what is kept with Spark's answers."""

import io
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from pyiceberg.manifest import DataFile
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.transforms import DayTransform, IdentityTransform
from pyiceberg.typedef import Record
from pyiceberg.types import DateType, StringType, TimestampType
from sqlalchemy import select, update

from tablesleuth.db import FileList, SchemaVersion, Snapshot, TaskStatus, TrackedTable
from tablesleuth.services import inspection, library, tasks
from tablesleuth.services.connections import catalogs
from tablesleuth.services.inspection import iceberg, store
from tablesleuth.services.storage import LocationRules, iceberg_io
from tablesleuth.services.tables import check as check_module
from tablesleuth.services.tables import open as open_module
from tablesleuth.workers import harness
from tablesleuth.workers.inspection import _inspect

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"
EXPECTED = {
    name: answer
    for file in TABLES.glob("expected-iceberg*.json")
    for name, answer in json.loads(file.read_text(encoding="utf-8")).items()
}
# PyIceberg can't open the one with a variant column.
READABLE = sorted(set(EXPECTED) - {"iceberg/v3_variant"})


@pytest.fixture
def tables(tmp_path, monkeypatch):
    """The test tables, copied to where a test may change them."""
    for name in EXPECTED:
        shutil.copytree(TABLES / name, tmp_path / name)
    shutil.copytree(TABLES / "iceberg/elsewhere", tmp_path / "iceberg/elsewhere")
    rules = LocationRules.parse(f"/fixtures={tmp_path}")
    for module in (iceberg_io, open_module, check_module, catalogs):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return tmp_path


@pytest.fixture
def inspect(sessions, table_ids):
    """Point the table "orders" at a path, and inspect it as a worker does."""

    async def use(path):
        async with sessions() as session:
            await session.execute(
                update(TrackedTable)
                .where(TrackedTable.id == table_ids[0])
                .values(source={"kind": "path", "path": path})
            )
            await session.commit()
            task_id = (await inspection.start(session, table_ids[0])).id
        await harness._run(task_id, _inspect)
        async with sessions() as session:
            return await tasks.get_task(session, task_id)

    return use


def _newest(tables, name):
    version = (tables / name / "metadata/version-hint.text").read_text().strip()
    return f"/fixtures/{name}/metadata/v{version}.metadata.json"


def _edit(file, change):
    metadata = json.loads(file.read_text(encoding="utf-8"))
    change(metadata)
    file.write_text(json.dumps(metadata), encoding="utf-8")


async def _snapshots(client, table_ids, query=""):
    response = await client.get(f"/api/tables/{table_ids[0]}/snapshots{query}")
    assert response.status_code == 200
    return response.json()


async def _files(sessions):
    async with sessions() as session:
        [found] = await session.scalars(select(FileList))
    return found.files, pq.read_table(io.BytesIO(found.data)).to_pylist()


@pytest.mark.parametrize("name", READABLE)
async def test_history_and_files_match_spark(sessions, client, tables, table_ids, inspect, name):
    answer = EXPECTED[name]
    task = await inspect(_newest(tables, name))
    assert task.status is TaskStatus.COMPLETED
    assert task.result_summary == {
        "result": "complete",
        "new_snapshots": len(answer["snapshots"]),
    }

    page = await _snapshots(client, table_ids)
    assert page["total"] == len(answer["snapshots"])
    oldest_first = page["snapshots"][::-1]
    for found, spark in zip(oldest_first, answer["snapshots"], strict=True):
        assert (found["snapshot_id"], found["operation"]) == (spark["id"], spark["operation"])
        assert found["rows"] == (None if found["delete_files"] else spark["rows"])
        assert found["stored_rows"] >= spark["rows"]
    assert [each["is_current"] for each in page["snapshots"]] == [True] + [False] * (
        len(oldest_first) - 1
    )

    files, listed = await _files(sessions)
    contents = Counter(file["content"] for file in listed)
    by_content = {"0": "data", "2": "equality deletes"}
    by_content["1"] = "deletion vector" if "deletion_vectors" in name else "position deletes"
    assert contents == {by_content[key]: n for key, n in answer["files_by_content"].items()}
    assert files == len({file["path"] for file in listed})
    current = page["snapshots"][0]
    assert current["data_files"] == contents["data"]
    assert current["delete_files"] == len(listed) - contents["data"]
    assert (
        sum(file["rows"] for file in listed if file["content"] == "data")
        == (current["stored_rows"])
    )


async def test_partitions_of_every_layout_are_kept(sessions, tables, inspect):
    await inspect(_newest(tables, "iceberg/v2_evolved"))
    _, listed = await _files(sessions)
    layouts = {tuple(name for name, _ in file["partition"]) for file in listed}
    assert layouts == {("category",), ("category", "id_bucket_4")}
    names = [[name for _, name in schema] for schema in await _schemas(sessions)]
    assert names == [
        ["id", "category", "amount"],
        ["id", "category", "amount", "note"],
        ["id", "category", "total", "note"],
    ]


def test_partition_values_are_written_for_people():
    spec = PartitionSpec(
        PartitionField(1, 1000, DayTransform(), "at_day"),
        PartitionField(2, 1001, IdentityTransform(), "on"),
        PartitionField(3, 1002, IdentityTransform(), "region"),
    )
    kinds = {1: TimestampType(), 2: DateType(), 3: StringType()}
    file = DataFile.from_args(partition=Record(20000, 19999, None))
    assert iceberg._partition(file, spec, kinds) == {
        "at_day": "2024-10-04",
        "on": "2024-10-03",
        "region": None,
    }


async def _schemas(sessions):
    async with sessions() as session:
        found = await session.scalars(select(SchemaVersion).order_by(SchemaVersion.schema_id))
        return [[(field["id"], field["name"]) for field in each.fields] for each in found]


async def test_a_second_inspection_reads_only_what_is_new(
    sessions, client, tables, table_ids, inspect, monkeypatch
):
    read = []
    original = iceberg.read_manifest

    def count(table, manifest):
        read.append(manifest.manifest_path)
        return original(table, manifest)

    monkeypatch.setattr(iceberg, "read_manifest", count)
    name = "iceberg/v2_position_deletes"
    answer = EXPECTED[name]["snapshots"]
    versions = sorted((tables / name / "metadata").glob("v*.metadata.json"))
    counts = [len(json.loads(file.read_text())["snapshots"]) for file in versions]
    before = versions[counts.index(3)].name

    first = await inspect(f"/fixtures/{name}/metadata/{before}")
    assert first.result_summary["new_snapshots"] == 3
    assert read
    read.clear()
    again = await inspect(f"/fixtures/{name}/metadata/{before}")
    assert again.result_summary == {"result": "complete", "new_snapshots": 0}
    assert read == []
    later = await inspect(_newest(tables, name))
    assert later.result_summary["new_snapshots"] == len(answer) - 3
    assert read

    page = await _snapshots(client, table_ids, "?limit=2&offset=1")
    assert page["total"] == len(answer)
    assert [each["snapshot_id"] for each in page["snapshots"]] == [
        each["id"] for each in answer[-2:-4:-1]
    ]
    past = (await client.get(f"/api/tables/{table_ids[0]}/inspections")).json()
    assert [each["new_snapshots"] for each in past] == [len(answer) - 3, 0, 3]
    assert past[0]["snapshot_id"] == answer[-1]["id"]


async def test_snapshots_that_the_table_dropped_are_kept(client, tables, table_ids, inspect):
    path = _newest(tables, "iceberg/v1_copy_on_write")
    await inspect(path)

    def expire(metadata):
        metadata["snapshots"] = metadata["snapshots"][-1:]
        metadata["snapshot-log"] = metadata["snapshot-log"][-1:]

    _edit(tables / path.removeprefix("/fixtures/"), expire)
    task = await inspect(path)
    assert task.result_summary["new_snapshots"] == 0
    found = (await _snapshots(client, table_ids))["snapshots"]
    assert [each["in_table"] for each in found] == [True, False, False]
    assert [each["is_current"] for each in found] == [True, False, False]


async def test_a_recreated_table_starts_a_new_history(sessions, client, tables, table_ids, inspect):
    await inspect(_newest(tables, "iceberg/v1_copy_on_write"))
    await inspect(_newest(tables, "iceberg/v3_default_values"))
    page = await _snapshots(client, table_ids)
    assert page["total"] == 2
    async with sessions() as session:
        assert len((await session.scalars(select(Snapshot))).all()) == 5
        assert (await library.get_table(session, table_ids[0])).recreated_at is not None


async def test_files_that_cannot_be_listed_make_it_partial(client, tables, table_ids, inspect):
    for file in (tables / "iceberg/v2_evolved/metadata").glob("*-m*.avro"):
        file.unlink()
    path = _newest(tables, "iceberg/v2_evolved")
    task = await inspect(path)
    assert (task.status, task.result_summary["result"]) == (TaskStatus.COMPLETED, "partial")
    [past] = (await client.get(f"/api/tables/{table_ids[0]}/inspections")).json()
    assert past["missing"] == ["The list of files: A file or folder of this table doesn't exist"]
    assert (await _snapshots(client, table_ids))["total"] == 2

    # The next one tries again.
    shutil.copytree(
        TABLES / "iceberg/v2_evolved", tables / "iceberg/v2_evolved", dirs_exist_ok=True
    )
    assert (await inspect(path)).result_summary["result"] == "complete"


async def test_a_table_that_cannot_be_read(client, tables, table_ids, inspect):
    task = await inspect(_newest(tables, "iceberg/v3_variant"))
    assert task.result_summary["result"] == "unreadable"
    [past] = (await client.get(f"/api/tables/{table_ids[0]}/inspections")).json()
    assert "variant" in past["missing"][0]
    table = (await client.get(f"/api/tables/{table_ids[0]}")).json()
    assert table["report"]["result"] == "unreadable"


async def test_a_table_that_is_gone_fails_the_task(client, tables, table_ids, inspect):
    task = await inspect("/fixtures/missing")
    reason = "There is no Iceberg or Delta table at this path"
    assert (task.status, task.progress_message) == (TaskStatus.FAILED, reason)
    table = (await client.get(f"/api/tables/{table_ids[0]}")).json()
    assert (table["check_error"], table["report"]["result"]) == (reason, "readable")


async def test_a_table_without_snapshots(sessions, client, tables, table_ids, inspect):
    path = _newest(tables, "iceberg/v1_copy_on_write")

    def empty(metadata):
        metadata |= {"snapshots": [], "snapshot-log": [], "refs": {}, "current-snapshot-id": -1}

    _edit(tables / path.removeprefix("/fixtures/"), empty)
    assert (await inspect(path)).result_summary == {"result": "complete", "new_snapshots": 0}
    assert (await _snapshots(client, table_ids)) == {"total": 0, "snapshots": []}
    assert len(await _schemas(sessions)) == 1


async def test_totals_that_are_not_recorded_stay_unknown(client, tables, table_ids, inspect):
    path = _newest(tables, "iceberg/v1_copy_on_write")

    def forget(metadata):
        metadata["snapshots"][0]["summary"] = {"operation": "append"}

    _edit(tables / path.removeprefix("/fixtures/"), forget)
    await inspect(path)
    oldest = (await _snapshots(client, table_ids))["snapshots"][-1]
    assert [oldest[name] for name in ("data_files", "delete_files", "bytes", "rows")] == [None] * 4


async def test_a_table_without_an_id_is_not_taken_for_a_new_one(client, tables, table_ids, inspect):
    path = _newest(tables, "iceberg/v1_copy_on_write")
    _edit(tables / path.removeprefix("/fixtures/"), lambda metadata: metadata.pop("table-uuid"))
    await inspect(path)
    assert (await inspect(path)).result_summary["new_snapshots"] == 0
    assert (await client.get(f"/api/tables/{table_ids[0]}")).json()["recreated_at"] is None


async def test_only_the_newest_file_lists_are_kept(
    sessions, tables, table_ids, inspect, monkeypatch
):
    monkeypatch.setattr(store, "LISTS_KEPT", 2)
    await inspect(_newest(tables, "iceberg/v2_position_deletes"))
    async with sessions() as session:
        table = await library.get_table(session, table_ids[0])
        rows = (await session.scalars(select(Snapshot.id).order_by(Snapshot.id))).all()
        for row in rows[:3]:
            await store.save_files(session, table, row, 1, b"x")
        kept = (await session.scalars(select(FileList.snapshot_row))).all()
    assert set(kept) == set(rows[1:3])


async def test_starting_one(client, queue, table_ids):
    url = f"/api/tables/{table_ids[0]}/inspections"
    first = await client.post(url)
    second = await client.post(url)
    assert (first.status_code, second.status_code) == (202, 202)
    assert first.json()["id"] == second.json()["id"]
    assert (first.json()["table_name"], len(queue)) == ("orders", 1)
    for method, path in (
        ("POST", "inspections"),
        ("GET", "inspections"),
        ("GET", "snapshots"),
    ):
        response = await client.request(method, f"/api/tables/0/{path}")
        assert response.status_code == 404


def test_the_workers_parent_process_does_not_load_delta_rs():
    code = (
        "import sys; from tablesleuth.workers.celery_app import celery_app; "
        "celery_app.loader.import_default_modules(); "
        "assert 'tablesleuth.inspect' in celery_app.tasks; "
        "sys.exit('deltalake' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
