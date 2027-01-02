"""Shows how the schemas of the test tables changed, and what else the tables say."""

import json

import pyarrow as pa
import pytest
from deltalake import CommitProperties, write_deltalake
from sqlalchemy import select, update

from tablesleuth.db import Snapshot
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.inspection import steps
from tests.db.test_file_lists import list_files
from tests.db.test_inspections import EXPECTED, _edit, _newest

__all__ = ["list_files"]

BRANCHES = "iceberg/v2_branches"


@pytest.fixture
def ask(client, table_ids):
    """Ask for one part of the table "orders"."""

    async def use(part):
        response = await client.get(f"/api/tables/{table_ids[0]}/{part}")
        assert response.status_code == 200
        return response.json()

    return use


def _changes(step):
    return [
        (each["kind"], each["column"], each["before"], each["after"]) for each in step["changes"]
    ]


async def test_iceberg_changes_name_the_first_snapshot_that_has_them(tables, inspect, ask):
    await inspect(_newest(tables, BRANCHES))
    found = await ask("schema")
    first, second, _, last = [each["id"] for each in EXPECTED[BRANCHES]["snapshots"]]
    assert [(each["when"], each["snapshot_id"]) for each in found["steps"]] == [
        ("after", last),
        ("in", last),
        ("in", second),
        ("first", first),
    ]
    assert [_changes(each) for each in found["steps"]] == [
        [
            ("renamed", "address.town", "address.city", "address.town"),
            ("type", "address.zip", "int", "long"),
        ],
        [("dropped", "note", "string", None)],
        [("added", "note", None, "string")],
        [],
    ]
    assert [each["nested"] for each in found["columns"]] == [False, False, True, True, False, True]
    assert [(each["path"], each["type"]) for each in found["columns"]] == [
        ("id", "long"),
        ("address", "struct"),
        ("address.town", "string"),
        ("address.zip", "long"),
        ("tags", "list<struct>"),
        ("tags.element.name", "string"),
    ]


async def test_iceberg_details_match_spark(tables, inspect, ask):
    assert await ask("details") is None
    await inspect(_newest(tables, BRANCHES))
    details = await ask("details")
    refs = {each["name"]: each for each in details["refs"]}
    assert {(name, each["kind"].upper(), each["snapshot_id"]) for name, each in refs.items()} == {
        (each["name"], each["type"], each["snapshot_id"]) for each in EXPECTED[BRANCHES]["refs"]
    }
    day = 86_400_000
    kept = ("max_age_ms", "min_snapshots", "max_snapshot_age_ms")
    assert [refs["first load"][name] for name in kept] == [365 * day, None, None]
    assert [refs["audit"][name] for name in kept] == [30 * day, 3, 7 * day]
    assert [refs["main"][name] for name in kept] == [None, None, None]
    assert details["partitioned_by"] == ["truncate(100, id)"]
    assert details["sorted_by"] == []
    assert details["properties"]["comment"] == "Made for tests"
    assert details["statistics"] == []
    assert (details["upkeep"]["old_files"], details["upkeep"]["old_bytes"]) == (1, 1878)
    assert details["upkeep"]["commits_since_checkpoint"] is None


async def test_statistics_files_are_listed(tables, inspect, ask):
    await inspect("/fixtures/iceberg/v2_maintained")
    found = (await ask("details"))["statistics"]
    snapshots = [each["id"] for each in EXPECTED["iceberg/v2_maintained"]["snapshots"]]
    # Spark made them for the snapshot that the tag keeps, and again for the last one.
    assert {each["snapshot_id"] for each in found} == {snapshots[0], snapshots[-1]}
    assert all(each["kind"] == "columns" and each["bytes"] > 0 for each in found)


async def test_secrets_in_properties_are_not_kept(tables, inspect, ask):
    path = _newest(tables, BRANCHES)
    file = tables / path.removeprefix("/fixtures/")
    _edit(file, lambda metadata: metadata["properties"].update({"s3.secret-access-key": "abc"}))
    await inspect(path)
    details = await ask("details")
    assert details["properties"]["s3.secret-access-key"] == "Hidden"
    assert "abc" not in json.dumps(details)


async def test_details_go_when_the_table_becomes_unreadable(tables, inspect, ask):
    path = _newest(tables, BRANCHES)
    await inspect(path)
    file = tables / path.removeprefix("/fixtures/")
    _edit(file, lambda metadata: metadata["properties"].update({"encryption.key-id": "k"}))
    await inspect(path)
    assert await ask("details") is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "column_mapping",
            [
                ("in", "3", [("dropped", "amount", "double", None)]),
                ("in", "2", [("renamed", "kind", "category", "kind")]),
                ("first", "0", []),
            ],
        ),
        (
            "type_widening",
            [
                ("in", "3", [("type", "amount", "float", "double")]),
                ("in", "2", [("type", "id", "integer", "long")]),
                ("first", "0", []),
            ],
        ),
    ],
)
async def test_delta_changes_name_the_version(tables, inspect, ask, name, expected):
    await inspect(f"/fixtures/delta/{name}")
    steps = (await ask("schema"))["steps"]
    assert [(each["when"], each["snapshot_id"], _changes(each)) for each in steps] == expected


async def test_the_columns_of_every_iceberg_version(tables, inspect, ask):
    await inspect(_newest(tables, BRANCHES))
    first, second, _, last = [each["id"] for each in EXPECTED[BRANCHES]["snapshots"]]
    names = {}
    for version in (first, second, last, "current"):
        found = await ask(f"snapshots/{version}/schema")
        assert found["snapshot"]["snapshot_id"] == (last if version == "current" else version)
        names[version] = {each["path"]: each["id"] for each in found["columns"]}
    assert "note" not in names[first]
    assert "note" in names[second]
    # The table was changed after its last version, which still has the older name.
    assert "address.city" in names[last]
    now = {each["path"]: each["id"] for each in (await ask("schema"))["columns"]}
    assert now["address.town"] == names[last]["address.city"]
    assert all(now.values())


async def test_the_columns_of_delta_versions(sessions, tables, inspect, ask):
    await inspect("/fixtures/delta/type_widening")
    types = [
        {each["path"]: each["type"] for each in found["columns"]}["id"]
        for found in [await ask(f"snapshots/{version}/schema") for version in (0, 2)]
    ]
    assert types == ["integer", "long"]
    assert {each["id"] for each in (await ask("schema"))["columns"]} == {None}
    # As if this version had never been read.
    async with sessions() as session:
        await session.execute(
            update(Snapshot).where(Snapshot.snapshot_id == "0").values(schema_id=None)
        )
        await session.commit()
    assert (await ask("snapshots/0/schema"))["columns"] is None


async def test_column_mapping_has_ids(tables, inspect, ask):
    await inspect("/fixtures/delta/column_mapping")
    assert all(each["id"] for each in (await ask("schema"))["columns"])


async def test_what_changes_left_behind(tables, inspect, ask):
    await inspect("/fixtures/delta/compacted")
    upkeep = (await ask("details"))["upkeep"]
    assert upkeep["commits_since_checkpoint"] == 4
    assert (upkeep["old_files"], upkeep["expired_files"], upkeep["problem"]) == (24, 0, None)
    assert upkeep["old_bytes"] > 0


async def _expire_at_once(tables, name, **more):
    """Let a table's settings keep only the snapshots that they have to."""
    path = _newest(tables, name)
    _edit(
        tables / path.removeprefix("/fixtures/"),
        lambda metadata: metadata.setdefault("properties", {}).update(
            {"history.expire.max-snapshot-age-ms": "0", **more}
        ),
    )
    return path


async def test_what_expiring_old_snapshots_would_delete(tables, inspect, ask):
    await inspect(await _expire_at_once(tables, "iceberg/v2_compacted"))
    assert (await ask("details"))["upkeep"] == {
        "commits_since_checkpoint": None,
        "old_files": 48,
        "old_bytes": 70_013,
        "expired_files": 48,
        "expired_bytes": 70_013,
        "problem": None,
    }


async def test_old_files_are_known_without_the_settings(tables, inspect, ask):
    wrong = {"history.expire.min-snapshots-to-keep": "some"}
    await inspect(await _expire_at_once(tables, "iceberg/v2_compacted", **wrong))
    upkeep = (await ask("details"))["upkeep"]
    assert (upkeep["old_files"], upkeep["expired_files"]) == (48, None)
    assert upkeep["problem"].endswith("min-snapshots-to-keep is not a number")


async def test_a_lost_list_of_an_old_snapshot_only_hides_its_files(tables, inspect, ask):
    path = tables / _newest(tables, "iceberg/v2_compacted").removeprefix("/fixtures/")
    oldest = json.loads(path.read_text(encoding="utf-8"))["snapshots"][0]["manifest-list"]
    (tables / oldest.partition("/fixtures/")[2]).unlink()
    task = await inspect(f"/fixtures/{path.relative_to(tables).as_posix()}")
    assert task.result_summary["result"] == "complete"
    upkeep = (await ask("details"))["upkeep"]
    assert (upkeep["old_files"], upkeep["expired_files"]) == (None, None)
    assert upkeep["problem"]


async def test_old_files_that_could_not_be_looked_for(tables, inspect, ask, monkeypatch):
    def fail(_):
        raise ConnectionFailedError("No access")

    monkeypatch.setattr(steps, "find_old_files", fail)
    await inspect("/fixtures/delta/compacted")
    upkeep = (await ask("details"))["upkeep"]
    assert (upkeep["old_files"], upkeep["problem"]) == (None, "No access")


async def test_delta_details(tables, inspect, ask):
    await inspect("/fixtures/delta/partitioned")
    details = await ask("details")
    assert (details["refs"], details["partitioned_by"]) == ([], ["area", "day"])
    assert details["properties"]["delta.enableDeletionVectors"] == "true"


async def test_a_default_value_is_shown(tables, inspect, ask):
    await inspect(_newest(tables, "iceberg/v3_default_values"))
    columns = {each["path"]: each["default"] for each in (await ask("schema"))["columns"]}
    assert columns == {"id": None, "category": None, "amount": None, "level": "7"}


async def test_unknown_tables(client):
    for part in ("schema", "details", "snapshots/1/schema"):
        assert (await client.get(f"/api/tables/0/{part}")).status_code == 404


async def test_what_users_wrote_in_a_delta_commit_is_not_kept(sessions, tables, inspect, ask):
    folder = tables / "delta/secrets"
    note = CommitProperties(custom_metadata={"note": "abc123"})
    write_deltalake(folder, pa.table({"id": [1]}), commit_properties=note)
    # As another writer could have done. delta-rs refuses to write a property that it doesn't know.
    file = folder / "_delta_log/00000000000000000000.json"
    actions = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    for action in actions:
        if "metaData" in action:
            action["metaData"]["configuration"] = {"adls.account-key": "abc123"}
        if "commitInfo" in action:
            assert action["commitInfo"]["note"] == "abc123"
            action["commitInfo"]["operationParameters"]["metadata"] = "abc123"
    file.write_text("\n".join(json.dumps(action) for action in actions), encoding="utf-8")
    await inspect("/fixtures/delta/secrets")
    assert (await ask("details"))["properties"] == {"adls.account-key": "Hidden"}
    async with sessions() as session:
        [summary] = await session.scalars(select(Snapshot.summary))
    assert summary["operation"]
    assert "abc123" not in json.dumps(summary)


async def test_what_searches_open_in_each_version(
    client, tables, table_ids, inspect, ask, list_files
):
    await inspect("/fixtures/delta/partitioned")
    found = await ask("snapshots/current/searches")
    assert (found["files"], found["left_out"]) == (2, 0)
    assert [(each["path"], each["files"]) for each in found["columns"]] == [
        ("id", 1),
        ("area", 1),
        ("day", 1),
    ]
    schema = await ask("snapshots/current/schema")
    assert [each["id"] for each in schema["columns"]] == [each["id"] for each in found["columns"]]
    # Until its files are listed, nothing is known about an older version.
    assert await ask("snapshots/1/searches") is None
    await list_files("1")
    assert [each["path"] for each in (await ask("snapshots/1/searches"))["columns"]] == [
        "id",
        "region",
        "day",
    ]
    missing = await client.get(f"/api/tables/{table_ids[0]}/snapshots/99/searches")
    assert missing.status_code == 404


async def test_an_iceberg_table_has_the_size_of_each_column(tables, inspect, ask):
    await inspect(_newest(tables, "iceberg/v2_evolved"))
    found = await ask("snapshots/current/searches")
    columns = {each["path"]: each for each in found["columns"]}
    assert (found["files"], columns["category"]["files"]) == (25, 5)
    assert columns["id"]["bytes"] > 0
    assert (columns["note"]["bytes"], columns["note"]["without_limits"]) == (None, 5)
