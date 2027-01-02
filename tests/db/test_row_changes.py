"""Finds changed rows as a worker does, and checks them with all rows of both versions."""

import json
from collections import Counter
from itertools import pairwise

import pytest
import pytest_asyncio
from sqlalchemy import delete, update

from tablesleuth.db import FileList, Snapshot
from tablesleuth.services import tasks
from tablesleuth.services.queries import duck, scans, subjects
from tablesleuth.services.row_changes import steps
from tablesleuth.services.storage import LocationRules
from tablesleuth.workers import harness
from tablesleuth.workers.row_changes import _compare_rows
from tests.db.test_comparisons import listed
from tests.db.test_file_lists import list_files
from tests.db.test_samples import extensions, redis

__all__ = ["extensions", "list_files", "listed", "redis"]


@pytest.fixture(autouse=True)
def allowed(tables, monkeypatch):
    rules = LocationRules.parse(f"/fixtures={tables}")
    for module in (scans, subjects, steps):
        monkeypatch.setattr(module, "rules", lambda: rules)


@pytest_asyncio.fixture
async def find(client, sessions, table_ids):
    """Compare the rows of two versions. Returns the finished task, and what it found."""

    async def use(before, after, *key):
        started = await client.post(
            f"/api/tables/{table_ids[0]}/comparison/rows",
            params={"before": before, "after": after},
            json={"key": list(key)},
        )
        assert started.status_code == 202, started.text
        number = started.json()["id"]
        await harness._run(number, _compare_rows)
        async with sessions() as session:
            task = await tasks.get_task(session, number)
        return task, (await client.get(f"/api/row-changes/{number}")).json()

    return use


@pytest_asyncio.fixture
async def read(sessions, table_ids):
    """Read every row of a version, as text."""

    class Silent:
        async def progress(self, *_):
            pass

        async def log(self, *_):
            pass

    async def use(version, names):
        [scan] = await subjects.scan_versions(sessions, table_ids[0], [version], Silent())
        chosen = ", ".join(f"CAST({duck.quote_name(name)} AS VARCHAR)" for name in names)
        with duck.open_for(scan, scans.rules()) as connection:
            query = f"SELECT {chosen} FROM {scan.function}"
            return Counter(connection.execute(query, scan.arguments).fetchall())

    return use


@pytest.fixture
def compare_info(client, table_ids):
    """Return what comparing the rows of two versions takes."""

    async def use(before, after):
        address = f"/api/tables/{table_ids[0]}/comparison"
        found = await client.get(address, params={"before": before, "after": after})
        return found.json()["rows_to_read"]

    return use


@pytest.mark.parametrize(
    ("path", "every_file"),
    [
        # Sets of values, because reading everything is right when a schema or other deletes differ.
        ("delta/partitioned", {False, True}),
        ("delta/deletion_vectors", {False}),
        ("delta/column_mapping", {False, True}),
        ("iceberg/v2_equality_deletes", {False, True}),
        ("iceberg/v2_evolved", {True}),
        ("iceberg/v3_deletion_vectors", {False}),
    ],
)
async def test_the_numbers_are_those_of_all_rows(
    listed, find, read, compare_info, path, every_file
):
    versions = [
        each["snapshot_id"] for each in await listed(f"/fixtures/{path}") if each["in_table"]
    ]
    kinds = set()
    for before, after in [*pairwise(versions[-5:]), (versions[-1], versions[0])]:
        task, found = await find(before, after)
        assert task.progress_message == "Completed"
        names = [column["name"] for column in found["columns"]]
        old, new = await read(before, names), await read(after, names)
        added, removed = new - old, old - new
        assert (found["added"], found["removed"]) == (added.total(), removed.total())
        assert task.result_summary == {
            "added": added.total(),
            "removed": removed.total(),
            "changed": None,
        }
        for rows, expected in ((found["added_rows"], added), (found["removed_rows"], removed)):
            assert {tuple(row) for row in rows} <= set(expected)
            assert len(rows) == min(50, len(expected))
        # Each file was found by its name, or it would have read more than it said.
        assert found["every_file"] == (await compare_info(before, after))["every_file"]
        kinds.add(found["every_file"])
    assert kinds == every_file


async def test_a_key(listed, find, compare_info):
    versions = await listed("/fixtures/delta/deletion_vectors")
    before, after = versions[0]["snapshot_id"], versions[-1]["snapshot_id"]
    wanted = await compare_info(before, after)
    assert wanted["columns"][0] == "id"
    assert wanted["times"] == 3
    _, plain = await find(before, after)
    task, found = await find(before, after, "id", "id")
    assert json.loads(task.arguments["key"]) == found["key"] == ["id"]
    assert found["changed"] == task.result_summary["changed"]
    # A changed row is otherwise one that was removed and one that was added.
    assert found["added"] + found["changed"] == plain["added"]
    assert found["removed"] + found["changed"] == plain["removed"]


async def test_lists_that_are_gone(client, sessions, listed, find, compare_info):
    versions = [each["snapshot_id"] for each in await listed("/fixtures/delta/compacted")]
    async with sessions() as session:
        await session.execute(delete(FileList))
        await session.commit()
    assert await compare_info(*versions[:2]) is None
    task, found = await find(*versions[:2])
    assert task.status == "failed"
    assert task.progress_message == "The files of both versions have to be listed first"
    assert found == {"detail": "These rows are no longer kept"}


async def test_wrong_requests(client, table_ids, inspect):
    await inspect("/fixtures/delta/compacted")
    address = f"/api/tables/{table_ids[0]}/comparison/rows"
    for params, request, status in (
        ({"before": "0", "after": "999"}, {}, 404),
        ({"before": "0", "after": "x"}, {}, 422),
        ({"before": "0", "after": "1"}, {"key": ["a" * 900] * 1 + ["b" * 900, "c" * 900]}, 422),
        ({"before": "0", "after": "1"}, {"key": [""]}, 422),
    ):
        response = await client.post(address, params=params, json=request)
        assert response.status_code == status, response.text


async def test_a_version_that_the_table_no_longer_has(client, sessions, table_ids, inspect):
    await inspect("/fixtures/delta/compacted")
    async with sessions() as session:
        await session.execute(
            update(Snapshot).where(Snapshot.snapshot_id == "0").values(in_table=False)
        )
        await session.commit()
    response = await client.post(
        f"/api/tables/{table_ids[0]}/comparison/rows", params={"before": "0", "after": "1"}
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "The table no longer has version 0"}
