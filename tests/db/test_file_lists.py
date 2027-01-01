"""Lists the files of older snapshots, and compares them with Spark's answers."""

import json
from pathlib import Path

import pytest
from deltalake import DeltaTable

from tablesleuth.db import TaskStatus
from tablesleuth.services import inspection, tasks
from tablesleuth.workers import harness
from tablesleuth.workers.inspection import _list_files

ICEBERG = "/fixtures/iceberg/v2_position_deletes"
DELTA = "/fixtures/delta/deletion_vectors"


@pytest.fixture
def list_files(sessions, table_ids):
    """List the files of a snapshot of the table "orders", as a worker does."""

    async def use(snapshot_id):
        async with sessions() as session:
            arguments = {"snapshot_id": snapshot_id}
            task = await inspection.start(session, table_ids[0], inspection.LIST_FILES, **arguments)
        await harness._run(task.id, _list_files)
        async with sessions() as session:
            return await tasks.get_task(session, task.id)

    return use


@pytest.fixture
def pages(client, table_ids):
    """Ask for the files of a snapshot."""

    async def use(snapshot_id, **query):
        path = f"/api/tables/{table_ids[0]}/snapshots/{snapshot_id}/files"
        return await client.get(path, params=query)

    return use


@pytest.mark.parametrize("path", [ICEBERG, "/fixtures/iceberg/v3_deletion_vectors", DELTA])
async def test_the_files_of_every_version(
    client, tables, table_ids, inspect, list_files, pages, path
):
    await inspect(path)
    current = (await pages("current")).json()
    assert (current["stored"], current["snapshot"]["is_current"]) == (True, True)
    found = (await client.get(f"/api/tables/{table_ids[0]}/snapshots")).json()["snapshots"]
    for snapshot in found:
        snapshot_id = snapshot["snapshot_id"]
        if not snapshot["is_current"]:
            assert (await pages(snapshot_id)).json()["stored"] is False
            task = await list_files(snapshot_id)
            assert task.status is TaskStatus.COMPLETED
        # As many as the page asks for when it saves the list.
        page = (await pages(snapshot_id, limit=10_000)).json()
        assert page["snapshot"] == snapshot
        assert len(page["files"]) == page["total"]
        contents = page["contents"]
        data_files = contents.get("data", 0)
        assert data_files == snapshot["data_files"]
        assert sum(contents.values()) - data_files == snapshot["delete_files"]
        assert page["bytes"] == snapshot["bytes"]


@pytest.mark.parametrize("path", ["/fixtures/iceberg/v3_deletion_vectors", DELTA])
async def test_a_deletion_vector_names_its_data_file(tables, inspect, pages, path):
    await inspect(path)
    data = {file["path"] for file in (await pages("current", content="data")).json()["files"]}
    vectors = (await pages("current", content="deletion vector")).json()["files"]
    assert vectors
    assert {file["applies_to"] for file in vectors} <= data


async def test_one_task_for_each_version(client, tables, table_ids, inspect, queue):
    await inspect(ICEBERG)
    queue.clear()
    path = f"/api/tables/{table_ids[0]}/snapshots"
    versions = [each["snapshot_id"] for each in (await client.get(path)).json()["snapshots"][:2]]
    first, second = [(await client.post(f"{path}/{each}/files")).json() for each in versions]
    assert first["arguments"] == {"snapshot_id": versions[0]}
    assert first["id"] != second["id"]
    again = await client.post(f"{path}/current/files")
    assert (again.status_code, again.json()["id"]) == (202, first["id"])
    assert len(queue) == 2


async def test_versions_that_cannot_be_listed(
    client, tables, table_ids, inspect, list_files, pages
):
    for unknown in ("current", "1"):
        assert (await pages(unknown)).status_code == 404
    path = f"/api/tables/{table_ids[0]}/snapshots"
    started = await client.post(f"{path}/1/files")
    assert started.status_code == 404
    assert (await pages("x'y")).status_code == 422

    await inspect(ICEBERG)
    oldest = (await client.get(path)).json()["snapshots"][-1]["snapshot_id"]
    metadata = max(
        Path(tables, "iceberg/v2_position_deletes/metadata").glob("v*.json"),
        key=lambda file: int(file.name.split(".")[0][1:]),
    )
    content = json.loads(metadata.read_text(encoding="utf-8"))
    content["snapshots"] = [
        each for each in content["snapshots"] if str(each["snapshot-id"]) != oldest
    ]
    content["snapshot-log"] = []
    metadata.write_text(json.dumps(content), encoding="utf-8")
    task = await list_files(oldest)
    reason = "The table no longer has this snapshot"
    assert (task.status, task.progress_message) == (TaskStatus.FAILED, reason)


async def test_a_delta_version_whose_log_is_gone(tables, inspect, list_files):
    await inspect(DELTA)
    DeltaTable(tables / "delta/deletion_vectors").create_checkpoint()
    (tables / "delta/deletion_vectors/_delta_log" / f"{0:020}.json").unlink()
    task = await list_files("0")
    assert task.status is TaskStatus.FAILED
    assert "no longer has what it takes" in task.progress_message


async def test_another_table_in_its_place(tables, inspect, list_files, client, table_ids):
    await inspect(ICEBERG)
    path = f"/api/tables/{table_ids[0]}/snapshots"
    oldest = (await client.get(path)).json()["snapshots"][-1]["snapshot_id"]
    await inspect("/fixtures/iceberg/v1_copy_on_write")
    task = await list_files(oldest)
    assert task.progress_message.startswith("Another table has this place now")
