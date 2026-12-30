"""Tests for the table endpoints. The service behind them is replaced."""

import pytest
from fastapi.testclient import TestClient

from tablesleuth.main import app
from tablesleuth.schemas.tables import CatalogSource, PathSource, TableReport
from tablesleuth.services import tables
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError


@pytest.fixture
def client():
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def test_both_kinds_of_source_reach_the_service(client, monkeypatch):
    seen = []

    async def check(source):
        seen.append(source)
        return TableReport(result="readable", format="delta")

    monkeypatch.setattr(tables, "check_table", check)
    bodies = [
        {"kind": "path", "path": "s3://a/b"},
        {"kind": "catalog", "catalog": "c", "namespace": ["n"], "table": "t"},
    ]
    for body in bodies:
        assert client.post("/api/tables/check", json=body).json()["result"] == "readable"
    assert seen == [PathSource(**bodies[0]), CatalogSource(**bodies[1])]
    for wrong in ({}, {"kind": "path", "path": ""}, {**bodies[1], "namespace": []}):
        assert client.post("/api/tables/check", json=wrong).status_code == 422


@pytest.mark.parametrize(
    ("error", "status"), [(NotFoundError("why"), 404), (ConnectionFailedError("why"), 502)]
)
def test_failures_give_the_reason(client, monkeypatch, error, status):
    async def check(_source):
        raise error

    monkeypatch.setattr(tables, "check_table", check)
    response = client.post("/api/tables/check", json={"kind": "path", "path": "x"})
    assert (response.status_code, response.json()) == (status, {"detail": "why"})
