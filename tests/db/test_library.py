"""Tests for the library and its endpoints. Opening tables is replaced."""

import pytest

from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.inspections import TablePreview
from tablesleuth.schemas.tables import TableReport
from tablesleuth.services import inspection, library, tasks
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.storage import LocationRules
from tablesleuth.services.tables.under import FoundTable, FoundTables

ORDERS = {"kind": "catalog", "catalog": "lake", "namespace": ["sales"], "table": "orders"}


@pytest.fixture(autouse=True)
def check(monkeypatch, tmp_path):
    """Decide what opening a table gives: a report or an error."""
    result = {"next": TableReport(result="readable", format="iceberg", table_id="one", files=3)}

    async def check_table(_source):
        if isinstance(result["next"], Exception):
            raise result["next"]
        return result["next"].model_copy()

    monkeypatch.setattr(library.tables, "check_table", check_table)
    rules = LocationRules.parse(f"D:/lake={tmp_path}")
    monkeypatch.setattr(library, "rules", lambda: rules)
    return result


async def _add(client, source=ORDERS):
    response = await client.post("/api/tables", json=source)
    assert response.status_code == 201, response.text
    return response.json()


async def test_add_rename_and_remove(client):
    added = await _add(client)
    assert (added["name"], added["source"]) == ("sales.orders", ORDERS)
    assert (added["report"]["files"], added["check_error"]) == (3, None)
    path = f"/api/tables/{added['id']}"
    assert (await client.get(path)).json() == added

    renamed = await client.patch(path, json={"name": "  Orders "})
    assert renamed.json() == {**added, "name": "Orders"}
    assert (await client.patch(path, json={"name": "  "})).status_code == 422
    assert [each["name"] for each in (await client.get("/api/tables")).json()] == ["Orders"]

    removed = await client.delete(path)
    assert removed.status_code == 204
    assert (await client.get("/api/tables")).json() == []


async def test_an_unknown_table_is_a_404(client):
    path = "/api/tables/99"
    answers = [
        await client.get(path),
        await client.delete(path),
        await client.patch(path, json={"name": "x"}),
    ]
    assert [answer.status_code for answer in answers] == [404] * 3


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("s3://lake/orders", "s3a://lake/orders/"),
        ("D:/lake/orders", "file:///D:/lake\\orders/"),
    ],
)
async def test_the_same_table_is_added_once(client, first, second):
    assert (await _add(client, {"kind": "path", "path": first}))["name"] == "orders"
    again = await client.post("/api/tables", json={"kind": "path", "path": second})
    assert again.status_code == 409
    assert "as orders" in again.json()["detail"]


async def test_names_that_could_be_mixed_up_are_different_tables(client):
    await _add(client, {**ORDERS, "namespace": ["a", "b"], "table": "c"})
    await _add(client, {**ORDERS, "namespace": ["a"], "table": "b.c"})
    await _add(client, {**ORDERS, "catalog": "other", "namespace": ["a"], "table": "b.c"})


async def test_a_metadata_file_is_named_after_its_table(client):
    path = "s3://lake/orders/metadata/v3.metadata.json"
    assert (await _add(client, {"kind": "path", "path": path}))["name"] == "orders"


async def test_a_table_that_cannot_be_opened_is_not_added(client, check):
    for error, status in ((NotFoundError("gone"), 404), (ConnectionFailedError("down"), 502)):
        check["next"] = error
        response = await client.post("/api/tables", json=ORDERS)
        assert (response.status_code, response.json()["detail"]) == (status, str(error))
    outside = await client.post("/api/tables", json={"kind": "path", "path": "/etc"})
    assert outside.status_code == 502
    assert "outside the folders" in outside.json()["detail"]
    assert (await client.get("/api/tables")).json() == []


async def test_a_preview_adds_nothing(client, monkeypatch):
    found = TablePreview(
        report=TableReport(result="readable", format="iceberg", files=3),
        changed_at=None,
        columns=[],
    )
    asked = []

    async def preview(source):
        asked.append(source.model_dump())
        if source.kind == "path":
            raise NotFoundError("gone")
        return found

    monkeypatch.setattr(inspection, "preview", preview)
    response = await client.post("/api/tables/preview", json=ORDERS)
    assert (response.status_code, response.json()) == (200, found.model_dump(mode="json"))
    assert asked == [ORDERS]
    missing = await client.post("/api/tables/preview", json={"kind": "path", "path": "s3://a/b"})
    assert (missing.status_code, missing.json()["detail"]) == (404, "gone")
    assert (await client.get("/api/tables")).json() == []


async def test_found_tables_that_the_library_has(client, check, tmp_path, monkeypatch):
    """They are recognized by where they are, whatever they were added from."""
    places = {name: f"{tmp_path.resolve().as_posix()}/{name}" for name in ("a", "b", "c")}
    # From a catalog, whose table records its location in its own way.
    check["next"].location = "file:///D:/lake/a/"
    first = await _add(client)
    # One that could not be read has no location.
    check["next"] = TableReport(result="unreadable", format="iceberg")
    second = await _add(client, {"kind": "path", "path": "D:/lake/b"})
    check["next"] = TableReport(result="readable", format="delta", location="/other/computer/c")
    await _add(client, {"kind": "path", "path": "s3://lake/c"})

    async def find_tables(path):
        if path == "D:/none":
            raise NotFoundError("There is no folder at this path")
        tables = [FoundTable(name, place, "delta") for name, place in places.items()]
        return FoundTables([*tables, FoundTable("", tmp_path.as_posix(), "iceberg")])

    monkeypatch.setattr(library.tables, "find_tables", find_tables)
    found = (await client.get("/api/tables/below", params={"path": "D:/lake/"})).json()
    assert (found["path"], found["complete"]) == ("D:/lake/", True)
    assert [(each["path"], each["format"], each["library_id"]) for each in found["tables"]] == [
        ("D:/lake/a", "delta", first["id"]),
        ("D:/lake/b", "delta", second["id"]),
        ("D:/lake/c", "delta", None),
        ("D:/lake", "iceberg", None),
    ]
    missing = await client.get("/api/tables/below", params={"path": "D:/none"})
    assert (missing.status_code, missing.json()["detail"]) == (
        404,
        "There is no folder at this path",
    )
    assert (await client.get("/api/tables/below")).status_code == 422


async def test_a_failed_check_keeps_the_earlier_report(client, sessions):
    added = await _add(client)
    path = f"/api/tables/{added['id']}"
    async with sessions() as session:
        await library.save_check(session, added["id"], "expired")
    assert (await client.get(path)).json() == {**added, "check_error": "expired"}

    async with sessions() as session:
        await library.save_check(session, added["id"], TableReport(**added["report"]))
    after = (await client.get(path)).json()
    assert (after["check_error"], after["recreated_at"]) == (None, None)
    assert after["reported_at"] > added["reported_at"]


async def test_a_recreated_table_is_noticed_even_after_it_was_unreadable(client, sessions):
    added = await _add(client)
    unreadable = TableReport(result="unreadable", format="iceberg", problems=["variant"])
    other = TableReport(result="readable", format="iceberg", table_id="two")
    async with sessions() as session:
        table = await library.save_check(session, added["id"], unreadable)
        assert (table.report["result"], table.recreated_at) == ("unreadable", None)
        table = await library.save_check(session, added["id"], other)
        assert table.recreated_at is not None


async def test_adding_a_table_starts_its_inspection(client, check, queue, monkeypatch):
    added = await _add(client)
    [task] = (await client.get(f"/api/tasks?table_id={added['id']}")).json()
    assert (task["task_type"], task["table_name"]) == ("inspect", "sales.orders")
    assert queue == [("tablesleuth.inspect", [task["id"]])]

    check["next"] = TableReport(result="unreadable", format="iceberg", problems=["variant"])
    await _add(client, {**ORDERS, "table": "items"})
    assert len(queue) == 1

    def unreachable(*args, **kwargs):
        raise ConnectionError

    # The table is added all the same.
    monkeypatch.setattr(tasks.celery_app, "send_task", unreachable)
    check["next"] = TableReport(result="readable", format="iceberg")
    third = await _add(client, {**ORDERS, "table": "third"})
    [failed] = (await client.get(f"/api/tasks?table_id={third['id']}")).json()
    assert failed["status"] == "failed"
    assert len((await client.get("/api/tasks")).json()) == 2


async def test_maintenance_is_asked_for_the_table_in_the_library(client, monkeypatch):
    asked = []

    async def get_maintenance(*names):
        asked.append(names)
        return MaintenanceStatus(jobs=[], storage_class="STANDARD")

    monkeypatch.setattr(library, "get_maintenance", get_maintenance)
    added = await _add(client)
    answer = await client.get(f"/api/tables/{added['id']}/maintenance")
    assert answer.json()["storage_class"] == "STANDARD"
    assert asked == [("lake", ["sales"], "orders")]

    path = await _add(client, {"kind": "path", "path": "s3://lake/orders"})
    assert (await client.get(f"/api/tables/{path['id']}/maintenance")).status_code == 404
    assert (await client.get("/api/tables/99/maintenance")).status_code == 404
    assert len(asked) == 1


async def _move(client, table, catalog="glue"):
    return await client.put(f"/api/tables/{table['id']}/catalog", json={"catalog": catalog})


async def test_a_table_moves_to_the_new_name_of_its_catalog(client, sessions, check):
    added = await _add(client)
    async with sessions() as session:
        await library.save_check(session, added["id"], "There is no catalog named lake")
    check["next"] = TableReport(result="readable", format="iceberg", table_id="one", files=4)
    answer = await _move(client, added)
    assert answer.status_code == 200, answer.text
    moved = answer.json()
    assert moved["source"] == {**ORDERS, "catalog": "glue"}
    assert (moved["id"], moved["name"]) == (added["id"], added["name"])
    assert (moved["report"]["files"], moved["check_error"]) == (4, None)
    assert moved["recreated_at"] is None
    assert (await client.get(f"/api/tables/{added['id']}")).json() == moved
    # Its old place is free again, and its new one is taken.
    assert (await client.post("/api/tables", json=moved["source"])).status_code == 409
    await _add(client)


@pytest.mark.parametrize(
    ("known", "found", "expected"),
    [
        ({"table_id": "one"}, {"table_id": "two"}, 409),
        # The same place doesn't help when the ids differ.
        ({"table_id": "one", "location": "s3://a"}, {"table_id": "two", "location": "s3://a"}, 409),
        ({"location": "s3://a/"}, {"table_id": "one", "location": "s3://a"}, 200),
        ({"location": "s3://a"}, {"location": "s3://b"}, 409),
        ({}, {}, 409),
    ],
)
async def test_only_the_same_table_moves(client, check, known, found, expected):
    check["next"] = TableReport(result="readable", format="iceberg", **known)
    added = await _add(client)
    check["next"] = TableReport(result="readable", format="iceberg", **found)
    answer = await _move(client, added)
    assert answer.status_code == expected
    if expected == 409:
        assert answer.json()["detail"] == "glue has another table under this name"
        assert (await client.get(f"/api/tables/{added['id']}")).json() == added


async def test_a_table_that_cannot_move_stays_as_it_is(client, check):
    added = await _add(client)
    other = await _add(client, {**ORDERS, "catalog": "glue"})
    answer = await _move(client, added)
    assert answer.status_code == 409
    assert "as sales.orders" in answer.json()["detail"]

    for error, status in ((NotFoundError("gone"), 404), (ConnectionFailedError("down"), 502)):
        check["next"] = error
        answer = await _move(client, added, "rest")
        assert (answer.status_code, answer.json()["detail"]) == (status, str(error))
    assert (await client.get("/api/tables")).json() == [added, other]

    check["next"] = TableReport(result="readable", format="iceberg")
    path = await _add(client, {"kind": "path", "path": "s3://lake/orders"})
    assert (await _move(client, path)).status_code == 404
    assert (await _move(client, {"id": 99})).status_code == 404


async def test_a_table_that_is_added_during_the_move_wins(client, check, monkeypatch):
    added = await _add(client)
    report = check["next"]

    async def check_table(source):
        if not raced:
            raced.append(source)
            await _add(client, source.model_dump())
        return report.model_copy()

    raced = []
    monkeypatch.setattr(library.tables, "check_table", check_table)
    answer = await _move(client, added)
    assert (answer.status_code, answer.json()["detail"]) == (409, "This table was just added")
    assert (await client.get(f"/api/tables/{added['id']}")).json() == added
