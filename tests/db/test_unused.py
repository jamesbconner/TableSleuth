"""Plants files that nothing uses in the test tables, and checks that only those are found."""

import json
import os
import shutil
import time
import uuid
from urllib.parse import unquote

import pytest
from deltalake import DeltaTable

from tablesleuth.db import TaskStatus
from tablesleuth.services import tasks
from tablesleuth.services.unused import steps
from tablesleuth.workers import harness
from tablesleuth.workers.unused import _find_unused
from tests.db.conftest import TABLES
from tests.db.test_inspections import READABLE, _edit, _newest

DAY = 86_400
MAINTAINED = "iceberg/v2_maintained"
# In these, VACUUM may delete files at once.
NO_RETENTION = {"cleaned_log", "clustered", "z_ordered"}
DELTA = sorted(each.name for each in (TABLES / "delta").iterdir())


def _age(file, days):
    then = time.time() - days * DAY
    os.utime(file, (then, then))


def _plant(folder, name, size=10, days=10):
    file = folder / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"x" * size)
    _age(file, days)


@pytest.fixture
def old(tables):
    """The test tables, with files that are all old enough to be judged."""
    for file in tables.rglob("*"):
        if file.is_file():
            _age(file, 10)
    return tables


@pytest.fixture
def look(sessions, client, table_ids, inspect):
    """Look for unused files of a test table, as a worker does."""

    async def use(path):
        await inspect(path)
        started = await client.post(f"/api/tables/{table_ids[0]}/unused-files")
        assert started.status_code == 202
        await harness._run(started.json()["id"], _find_unused)
        async with sessions() as session:
            return await tasks.get_task(session, started.json()["id"])

    return use


@pytest.fixture
def found(client, table_ids):
    """Return what was found last."""

    async def use():
        response = await client.get(f"/api/tables/{table_ids[0]}/unused-files")
        assert response.status_code == 200
        return response.json()

    return use


@pytest.mark.parametrize("name", READABLE)
async def test_no_file_of_a_table_is_called_unused(old, look, found, name):
    task = await look(_newest(old, name))
    assert task.status is TaskStatus.COMPLETED, task.progress_message
    result = await found()
    assert (result["files"], result["bytes"], result["recent"], result["largest"]) == (0, 0, 0, [])
    assert result["listed"] == sum(file.is_file() for file in (old / name).rglob("*"))
    assert (result["elsewhere"] > 0) == (name == "iceberg/v2_data_elsewhere")


async def test_planted_files_are_found(old, look, found):
    folder = old / MAINTAINED
    _plant(folder, "data/lost.parquet", 500)
    _plant(folder, "data/category=c1/lost.parquet", 700)
    _plant(folder, "metadata/lost-m0.avro", 20)
    # Could be from a write that is still going on.
    _plant(folder, "data/being-written.parquet", days=2)
    # Iceberg leaves these alone too.
    _plant(folder, "data/.lost.parquet.crc")
    _plant(folder, "data/_temporary/0/part.parquet")
    _plant(folder, "data/_x=1/lost.parquet")

    await look(_newest(old, MAINTAINED))
    result = await found()
    assert [(each["path"], each["bytes"]) for each in result["largest"]] == [
        ("data/category=c1/lost.parquet", 700),
        ("data/lost.parquet", 500),
        ("metadata/lost-m0.avro", 20),
    ]
    assert (result["files"], result["bytes"], result["recent"]) == (3, 1220, 1)


async def test_partitions_can_have_a_name_that_looks_hidden(old, look, found):
    path = _newest(old, MAINTAINED)

    def partition(metadata):
        field = {"name": "_id", "transform": "identity", "source-id": 1, "field-id": 1000}
        metadata["partition-specs"].append({"spec-id": 7, "fields": [field]})

    _edit(old / path.removeprefix("/fixtures/"), partition)
    _plant(old / MAINTAINED, "data/_id=1/lost.parquet")
    await look(path)
    assert [each["path"] for each in (await found())["largest"]] == ["data/_id=1/lost.parquet"]


async def test_only_the_largest_are_listed(old, look, found, monkeypatch):
    monkeypatch.setattr(steps, "FILES_SHOWN", 1)
    for size in (1, 3, 2):
        _plant(old / MAINTAINED, f"data/lost-{size}.parquet", size)
    await look(_newest(old, MAINTAINED))
    result = await found()
    assert (result["files"], result["bytes"]) == (3, 6)
    assert [each["path"] for each in result["largest"]] == ["data/lost-3.parquet"]


async def test_files_of_versions_that_were_removed_without_them(old, look, found):
    """Some engines only take a version out of the metadata, and leave its files."""
    name = "iceberg/v1_copy_on_write"
    path = _newest(old, name)
    file = old / path.removeprefix("/fixtures/")

    def expire(metadata):
        metadata["snapshots"] = metadata["snapshots"][-1:]
        metadata["snapshot-log"] = metadata["snapshot-log"][-1:]
        metadata.pop("refs", None)

    _edit(file, expire)
    await look(path)
    # What Spark's remove_orphan_files lists for the same table.
    assert sorted(each["path"] for each in (await found())["largest"]) == [
        "data/00000-0-974b703a-8368-4b7a-9d5f-43e76b240cd5-0-00001.parquet",
        "metadata/ec8980b0-c245-425d-8734-346858109ce5-m0.avro",
        "metadata/snap-3613684083857161048-1-ec8980b0-c245-425d-8734-346858109ce5.avro",
        "metadata/snap-4405345848854519138-1-30f1a64f-795a-4d2b-a404-e2e9f201dc40.avro",
    ]


async def test_a_newer_copy_of_the_table_uses_its_files(old, look, found):
    """An older metadata file is opened, and what came after it is not unused."""
    name = "iceberg/v1_copy_on_write"
    await look(f"/fixtures/{name}/metadata/v2.metadata.json")
    assert (await found())["files"] == 0


async def _reason(look, found, path):
    task = await look(path)
    assert task.status is TaskStatus.FAILED
    assert await found() is None
    return task.progress_message


async def test_another_table_in_the_folder(old, look, found):
    folder = old / MAINTAINED
    _plant(folder, "data/lost.parquet")
    path = _newest(old, MAINTAINED)
    shutil.copytree(old / "iceberg/v2_evolved", folder / "inside")
    assert "Another table is in the same folder" in await _reason(look, found, path)
    shutil.rmtree(folder / "inside")
    _plant(folder, "_delta_log/00000000000000000000.json")
    assert "Another table is in the same folder" in await _reason(look, found, path)


async def test_a_table_that_was_created_again(old, look, found):
    path = _newest(old, MAINTAINED)
    metadata = json.loads((old / path.removeprefix("/fixtures/")).read_text(encoding="utf-8"))
    metadata["table-uuid"] = str(uuid.uuid4())
    other = old / MAINTAINED / "metadata/00004-first.metadata.json"
    other.write_text(json.dumps(metadata), encoding="utf-8")
    assert "metadata of another table" in await _reason(look, found, path)


async def test_the_same_files_under_another_name(old, look, found):
    """A bucket can have two names. Here the table names a folder that isn't its own."""
    path = _newest(old, MAINTAINED)

    def move(metadata):
        metadata["location"] = metadata["location"].replace("v2_maintained", "copy")

    shutil.copytree(old / MAINTAINED, old / "iceberg/copy", copy_function=shutil.copy2)
    shutil.rmtree(old / MAINTAINED / "data")
    _edit(old / path.removeprefix("/fixtures/"), move)
    # The metadata is in its folder too, but the table was opened from elsewhere.
    for file in (old / "iceberg/copy/metadata").glob("*.metadata.json"):
        file.unlink()
    assert "They may be the same ones" in await _reason(look, found, path)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"properties": {"gc.enabled": "false"}}, "gc.enabled is false"),
        ({"location": "s3://a1b2--table-s3"}, "S3 Tables doesn't show single files"),
    ],
)
async def test_tables_that_are_not_looked_at(old, look, found, change, reason):
    path = _newest(old, MAINTAINED)
    _edit(old / path.removeprefix("/fixtures/"), lambda metadata: metadata.update(change))
    assert reason in await _reason(look, found, path)


async def test_a_list_that_cannot_be_read(old, look, found):
    """What it names would look unused."""
    for file in (old / MAINTAINED / "metadata").glob("*-m0.avro"):
        file.unlink()
    await _reason(look, found, _newest(old, MAINTAINED))


@pytest.mark.parametrize("name", DELTA)
async def test_no_file_of_a_delta_table_is_called_unused(old, look, found, name):
    task = await look(f"/fixtures/delta/{name}")
    assert task.status is TaskStatus.COMPLETED, task.progress_message
    result = await found()
    assert (result["files"], result["recent"], result["elsewhere"]) == (0, 0, 0), result["largest"]
    assert result["listed"] == sum(file.is_file() for file in (old / "delta" / name).rglob("*"))
    assert result["wait_days"] == (3 if name in NO_RETENTION else 7)


@pytest.mark.parametrize("name", DELTA)
async def test_planted_files_in_a_delta_table(old, look, found, name):
    folder = old / "delta" / name
    _plant(folder, "lost.parquet", 500)
    _plant(folder, "day=1/lost.parquet", 700)
    _plant(folder, "deletion_vector_lost.bin", 20)
    _plant(folder, "_change_data/lost.parquet", 30)
    # Could be from a write that is still going on.
    _plant(folder, "being-written.parquet", days=2 if name in NO_RETENTION else 6)
    # VACUUM leaves these alone too.
    _plant(folder, ".lost.parquet.crc")
    _plant(folder, "_other/lost.parquet")
    _plant(folder, "_delta_log/lost.json")

    await look(f"/fixtures/delta/{name}")
    result = await found()
    assert [each["path"] for each in result["largest"]] == [
        "day=1/lost.parquet",
        "lost.parquet",
        "_change_data/lost.parquet",
        "deletion_vector_lost.bin",
    ]
    assert (result["files"], result["bytes"], result["recent"]) == (4, 1250, 1)
    assert result["command"] == f"VACUUM delta.`/fixtures/delta/{name}` DRY RUN"
    # A second opinion, from the library that would delete them.
    listed = DeltaTable(folder.as_posix()).vacuum(dry_run=True, full=True)
    assert {each["path"] for each in result["largest"]} <= {unquote(path) for path in listed}


def _log(folder, version, *actions):
    file = folder / f"_delta_log/{version:020}.json"
    file.write_text("\n".join(json.dumps(each) for each in actions), encoding="utf-8")


async def test_files_that_only_old_versions_name(old, look, found):
    """Until the log forgets them, somebody can go back to these versions."""
    folder = old / "delta/clustered"
    for file in (folder / "_delta_log").glob("*.crc"):
        file.unlink()
    gone = DeltaTable(folder.as_posix()).vacuum(dry_run=True)
    assert gone
    for name in gone:
        _plant(folder, name)
    await look("/fixtures/delta/clustered")
    assert (await found())["files"] == 0


async def test_changes_and_names_in_every_form(old, look, found):
    folder = old / "delta/clustering"
    version = len(list((folder / "_delta_log").glob("*.json")))
    names = {
        "_change_data/cdc-1.parquet": "_change_data/cdc-1.parquet",
        # As Spark writes it, with the name encoded once more.
        "area=a%20b/spark.parquet": "area=a%2520b/spark.parquet",
        "area=a b/encoded.parquet": "area=a%20b/encoded.parquet",
        "area=a%20b/as-it-is.parquet": "area=a%20b/as-it-is.parquet",
        "whole.parquet": f"{folder.as_posix()}/whole.parquet",
        "address.parquet": f"file://{'' if folder.as_posix().startswith('/') else '/'}"
        f"{folder.as_posix()}/address.parquet",
    }
    for file in names:
        _plant(folder, file)
    _plant(folder, "area=a%20b/lost.parquet")
    removed = [
        {"remove": {"path": name, "deletionTimestamp": 1, "dataChange": False}}
        for name in list(names.values())[1:]
    ]
    change = {"cdc": {"path": names["_change_data/cdc-1.parquet"], "size": 1}}
    _log(folder, version, *removed, change)
    await look("/fixtures/delta/clustering")
    result = await found()
    assert [each["path"] for each in result["largest"]] == ["area=a%20b/lost.parquet"]


async def test_a_delta_table_with_its_own_retention_time(old, look, found):
    folder = old / "delta/clustering"
    first = folder / f"_delta_log/{0:020}.json"
    actions = [json.loads(line) for line in first.read_text(encoding="utf-8").splitlines()]
    [about] = [each["metaData"] for each in actions if "metaData" in each]
    for version in range(1, 20):
        later = folder / f"_delta_log/{version:020}.json"
        if later.exists():
            assert '"metaData"' not in later.read_text(encoding="utf-8")
    for file in (folder / "_delta_log").glob("*.crc"):
        file.unlink()

    _plant(folder, "lost.parquet", days=10)
    for setting, days, files in (("interval 30 days", 30, 0), ("interval 1 day", 3, 1)):
        about["configuration"]["delta.deletedFileRetentionDuration"] = setting
        _log(folder, 0, *actions)
        await look("/fixtures/delta/clustering")
        result = await found()
        assert (result["wait_days"], result["files"], result["recent"]) == (days, files, 1 - files)


async def test_a_delta_table_with_another_table_in_its_folder(old, look, found):
    folder = old / "delta/clustering"
    _plant(folder, "lost.parquet")
    _plant(folder, "inside/_delta_log/00000000000000000000.json")
    path = "/fixtures/delta/clustering"
    assert "Another table is in the same folder" in await _reason(look, found, path)
    shutil.rmtree(folder / "inside")
    _plant(folder, "metadata/v1.metadata.json")
    assert "metadata of an Iceberg table" in await _reason(look, found, path)


async def test_a_part_of_the_log_that_cannot_be_read(old, look, found):
    """What it names would look unused."""
    for file in (old / "delta/v2_checkpoints/_delta_log").glob("0*.json"):
        if int(file.name.split(".")[0]) < 2:
            file.unlink()
    path = "/fixtures/delta/v2_checkpoints"
    assert (await look(path)).status is TaskStatus.COMPLETED
    # Spoil the one list that the remaining commits don't repeat.
    [sidecar] = (old / "delta/v2_checkpoints/_delta_log/_sidecars").glob("*02.checkpoint*")
    sidecar.write_bytes(b"not parquet")
    assert (await look(path)).status is TaskStatus.FAILED


async def test_unknown_tables(client):
    assert (await client.get("/api/tables/999999/unused-files")).status_code == 404
    assert (await client.post("/api/tables/999999/unused-files")).status_code == 404
