"""Compares snapshots of the test tables, and checks the result against what the writer recorded."""

import json
from collections import Counter
from datetime import timedelta
from itertools import pairwise

import pytest
from sqlalchemy import select, update
from tests.db.test_file_lists import DELTA, ICEBERG, list_files
from tests.db.test_inspections import _newest

from tablesleuth.db import FileList, Snapshot

__all__ = ["list_files"]

VECTORS = "/fixtures/iceberg/v3_deletion_vectors"


@pytest.fixture
def compare(client, table_ids):
    """Compare two snapshots of the table "orders"."""

    async def use(before, after, **query):
        params = {"before": before, "after": after, **query}
        response = await client.get(f"/api/tables/{table_ids[0]}/comparison", params=params)
        assert response.status_code == 200
        return response.json()

    return use


@pytest.fixture
def listed(client, table_ids, inspect, list_files):
    """Inspect a table and list the files of every version. Returns the versions, oldest first."""

    async def use(path):
        await inspect(path)
        found = (await client.get(f"/api/tables/{table_ids[0]}/snapshots")).json()["snapshots"]
        for each in found:
            await list_files(each["snapshot_id"])
        return found[::-1]

    return use


def _counts(files):
    """Return entries, rows and bytes for each change and kind."""
    return {
        (each["change"], each["content"]): (each["files"], each["rows"], each["bytes"])
        for each in files["groups"]
    }


@pytest.mark.parametrize(
    "name",
    ["v1_copy_on_write", "v2_position_deletes", "v2_equality_deletes", "v2_evolved", "v2_branches"],
)
async def test_iceberg_files_match_what_spark_recorded(tables, listed, compare, name):
    path = _newest(tables, f"iceberg/{name}")
    metadata = json.loads((tables / path.removeprefix("/fixtures/")).read_text(encoding="utf-8"))
    parents = {
        each["snapshot-id"]: each.get("parent-snapshot-id") for each in metadata["snapshots"]
    }
    await listed(path)
    compared = 0
    for snapshot in metadata["snapshots"]:
        parent = parents[snapshot["snapshot-id"]]
        if parent is None:
            continue
        compared += 1
        said = {key: int(value) for key, value in snapshot["summary"].items() if value.isdecimal()}
        files = (await compare(parent, snapshot["snapshot-id"]))["files"]
        entries, sizes = Counter(), Counter()
        for (change, content), (count, rows, size) in _counts(files).items():
            data = content == "data"
            entries[change, "files" if data else "deletes"] += count
            entries[change, "rows" if data else "deleted rows"] += rows
            sizes[change] += size
        assert entries["added", "files"] == said.get("added-data-files", 0)
        assert entries["removed", "files"] == said.get("deleted-data-files", 0)
        assert entries["added", "rows"] == said.get("added-records", 0)
        assert entries["removed", "rows"] == said.get("deleted-records", 0)
        assert entries["added", "deletes"] == said.get("added-delete-files", 0)
        assert entries["removed", "deletes"] == said.get("removed-delete-files", 0)
        assert sizes["added"] == said.get("added-files-size", 0)
        assert sizes["removed"] == said.get("removed-files-size", 0)
        assert not entries["deletes changed", "files"]
        total = said["total-data-files"] + said["total-delete-files"]
        assert files["unchanged"] == total - entries["added", "files"] - entries["added", "deletes"]
    assert compared


@pytest.mark.parametrize("path", [VECTORS, DELTA])
async def test_deletion_vectors_change_their_data_file(tables, listed, compare, path):
    versions = await listed(path)
    for before, after in pairwise(versions):
        rows = {}
        result = await compare(before["snapshot_id"], after["snapshot_id"], limit=500)
        for file in result["files"]["files"]:
            rows.setdefault(file["change"], []).append(file)
        added = rows.get("added", [])
        assert "removed" not in rows
        assert {file["content"] for file in added} <= {"data"}
        assert sum(file["rows"] for file in added) == after["stored_rows"] - before["stored_rows"]
        changed = rows.get("deletes changed", [])
        assert {file["content"] for file in changed} <= {"data"}
        deleted = [
            (each["stored_rows"] - each["rows"]) if each["rows"] is not None else None
            for each in (before, after)
        ]
        if None not in deleted:
            more = sum(file["deleted_after"] - file["deleted_before"] for file in changed)
            assert more == deleted[1] - deleted[0]
        assert bool(changed) == ("DELETE" in after["operation"].upper())
        entries = after["data_files"] + after["delete_files"]
        # Each changed data file has a vector that is not the same either.
        assert result["files"]["unchanged"] == entries - len(added) - 2 * len(changed)


async def test_a_second_delete_replaces_the_vectors(tables, listed, compare):
    first, second = (await listed(VECTORS))[-2:]
    files = (await compare(first["snapshot_id"], second["snapshot_id"]))["files"]
    assert files["unchanged"] == 0
    assert [(file["deleted_before"], file["deleted_after"]) for file in files["files"]] == [
        (5, 10)
    ] * 4
    # The other way round, as after a rollback.
    files = (await compare(second["snapshot_id"], first["snapshot_id"]))["files"]
    assert {(file["deleted_before"], file["deleted_after"]) for file in files["files"]} == {(10, 5)}


async def test_the_same_version_has_no_changes(tables, listed, compare):
    versions = await listed(ICEBERG)
    result = await compare("current", versions[-1]["snapshot_id"])
    files = result["files"]
    current = versions[-1]
    assert (files["groups"], files["total"], files["files"]) == ([], 0, [])
    assert files["unchanged"] == current["data_files"] + current["delete_files"]
    assert result["schema_changes"] == []


async def test_pages_and_one_kind_of_change(tables, listed, compare):
    versions = await listed(ICEBERG)
    ends = versions[0]["snapshot_id"], versions[-1]["snapshot_id"]
    everything = (await compare(*ends))["files"]
    kinds = Counter(file["change"] for file in everything["files"])
    assert set(kinds) == {"added"}
    paged = [
        file
        for offset in range(0, everything["total"], 3)
        for file in (await compare(*ends, limit=3, offset=offset))["files"]["files"]
    ]
    assert paged == everything["files"]
    none = (await compare(*ends, change="removed"))["files"]
    assert (none["total"], none["files"], none["groups"]) == (0, [], everything["groups"])


async def test_schema_changes_between_two_versions(tables, inspect, compare):
    await inspect("/fixtures/delta/column_mapping")
    result = await compare("1", "4")
    found = [(each["kind"], each["column"]) for each in result["schema_changes"]]
    assert found == [("dropped", "amount"), ("renamed", "kind")]


async def test_only_missing_lists_are_read(
    client, sessions, tables, table_ids, inspect, list_files, compare
):
    await inspect(ICEBERG)
    path = f"/api/tables/{table_ids[0]}"
    snapshots = (await client.get(f"{path}/snapshots")).json()["snapshots"]
    current, oldest = snapshots[0]["snapshot_id"], snapshots[-1]["snapshot_id"]
    result = await compare(oldest, "current")
    assert (result["files"], result["not_listed"]) == (None, [oldest])

    # A list that a comparison wants is the last to be dropped.
    async with sessions() as session:
        old = FileList.created_at - timedelta(days=1)
        await session.execute(update(FileList).values(created_at=old))
        await session.commit()
        before = await session.scalar(select(FileList.created_at))
    started = await client.post(f"{path}/comparison?before={oldest}&after={current}")
    assert started.status_code == 202
    assert [task["arguments"] for task in started.json()] == [{"snapshot_id": oldest}]
    async with sessions() as session:
        is_current = select(FileList.created_at).join(Snapshot).where(Snapshot.is_current)
        assert await session.scalar(is_current) > before

    both = await client.post(f"{path}/comparison?before={oldest}&after={oldest}")
    assert [task["id"] for task in both.json()] == [started.json()[0]["id"]]


async def test_what_cannot_be_compared(client, table_ids):
    path = f"/api/tables/{table_ids[0]}/comparison"
    for ask in (client.get, client.post):
        for query, status in {"?before=1&after=2": 404, "?before=1": 422}.items():
            response = await ask(path + query)
            assert response.status_code == status
        response = await ask(path + "?before=1&after=x")
        assert response.status_code == 422
