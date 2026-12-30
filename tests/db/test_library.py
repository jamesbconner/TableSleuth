"""Tests for the library and its endpoints. Opening tables is replaced."""

import httpx2
import pytest
import pytest_asyncio

from tablesleuth.api.dependencies import get_session
from tablesleuth.main import app
from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.tables import TableReport
from tablesleuth.services import library
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.storage import LocationRules

ORDERS = {"kind": "catalog", "catalog": "lake", "namespace": ["sales"], "table": "orders"}


@pytest_asyncio.fixture
async def client(sessions):
    """Call the API against the test database."""

    async def session():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = session
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost") as client:
        yield client
    app.dependency_overrides.clear()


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
        await client.post(f"{path}/check"),
    ]
    assert [answer.status_code for answer in answers] == [404] * 4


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


async def test_a_failed_check_keeps_the_earlier_report(client, check):
    added = await _add(client)
    path = f"/api/tables/{added['id']}/check"
    working, check["next"] = check["next"], ConnectionFailedError("expired")
    assert (await client.post(path)).json() == {**added, "check_error": "expired"}

    check["next"] = working
    after = (await client.post(path)).json()
    assert (after["check_error"], after["recreated_at"]) == (None, None)
    assert after["reported_at"] > added["reported_at"]


async def test_a_recreated_table_is_noticed_even_after_it_was_unreadable(client, check):
    added = await _add(client)
    path = f"/api/tables/{added['id']}/check"
    check["next"] = TableReport(result="unreadable", format="iceberg", problems=["variant"])
    unreadable = (await client.post(path)).json()
    assert (unreadable["report"]["result"], unreadable["recreated_at"]) == ("unreadable", None)
    check["next"] = TableReport(result="readable", format="iceberg", table_id="two")
    assert (await client.post(path)).json()["recreated_at"] is not None


async def test_a_table_removed_during_its_check(client, sessions, monkeypatch):
    added = await _add(client)

    async def remove_meanwhile(_source):
        async with sessions() as session:
            await library.remove_table(session, added["id"])
        return TableReport(result="readable", format="iceberg")

    monkeypatch.setattr(library.tables, "check_table", remove_meanwhile)
    assert (await client.post(f"/api/tables/{added['id']}/check")).status_code == 404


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
