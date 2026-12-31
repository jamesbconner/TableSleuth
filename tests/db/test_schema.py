"""Shows how the schemas of the test tables changed, and what else the tables say."""

import json

import pytest
from tests.db.test_inspections import EXPECTED, _edit, _newest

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
    for part in ("schema", "details"):
        assert (await client.get(f"/api/tables/0/{part}")).status_code == 404
