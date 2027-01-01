"""Tests for the connection endpoints. The services behind them are replaced."""

import pytest
from fastapi.testclient import TestClient

from tablesleuth.main import app
from tablesleuth.schemas.connections import CatalogTable
from tablesleuth.services import connections


@pytest.fixture
def client(with_key):
    with TestClient(app, base_url="http://localhost", headers=with_key) as client:
        yield client


def _returns(monkeypatch, name, result):
    calls = []

    async def replacement(*args):
        calls.append(args)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(connections, name, replacement)
    return calls


def test_names_reach_the_service_unchanged(client, monkeypatch):
    calls = _returns(monkeypatch, "list_tables", [CatalogTable(name="t", format="delta")])
    response = client.get("/api/catalogs/my%20lake/tables?namespace=a.b&namespace=c")
    assert response.json() == [{"name": "t", "format": "delta"}]
    assert calls == [("my lake", ["a.b", "c"])]
    assert client.get("/api/catalogs/x/tables").status_code == 422

    calls = _returns(monkeypatch, "list_namespaces", [["a"]])
    assert client.get("/api/catalogs/x/namespaces").json() == [["a"]]
    assert client.get("/api/catalogs/x/namespaces?parent=a").status_code == 200
    assert calls == [("x", ()), ("x", ["a"])]


@pytest.mark.parametrize(
    ("error", "status"),
    [(connections.NotFoundError("why"), 404), (connections.ConnectionFailedError("why"), 502)],
)
def test_failures_give_the_reason(client, monkeypatch, error, status):
    for name, path in (
        ("list_namespaces", "/api/catalogs/x/namespaces"),
        ("list_tables", "/api/catalogs/x/tables?namespace=a"),
        ("list_hive_tables", "/api/catalogs/x/hive-tables?namespace=a"),
    ):
        _returns(monkeypatch, name, error)
        response = client.get(path)
        assert (response.status_code, response.json()) == (status, {"detail": "why"})
