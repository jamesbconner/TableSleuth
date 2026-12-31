"""Tests for the health and status endpoints. The services behind them are replaced."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from tablesleuth import __version__
from tablesleuth.main import app
from tablesleuth.services import health


async def _works() -> None:
    """A service that answers."""


async def _fails() -> None:
    raise ConnectionError("password=hunter2 host=10.0.0.1")


async def _hangs() -> None:
    await asyncio.sleep(60)


@pytest.fixture
def services(monkeypatch):
    """Replace the three probes; each works unless a test says otherwise."""

    def replace(database=_works, redis=_works, replies=("a worker",)):
        monkeypatch.setattr(health, "_query_database", database)
        monkeypatch.setattr(health, "_ping_redis", redis)
        monkeypatch.setattr(health.celery_app.control, "ping", lambda timeout, limit: list(replies))

    replace()
    return replace


@pytest.fixture
def client(with_key):
    with TestClient(app, base_url="http://localhost", headers=with_key) as client:
        yield client


def _errors(response) -> dict[str, str | None]:
    return {service["name"]: service["error"] for service in response.json()["services"]}


def test_everything_works(services, client):
    response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["version"] == __version__
    assert _errors(response) == {"database": None, "redis": None, "worker": None}
    assert client.get("/api/health").status_code == 200


def test_a_failure_is_reported_without_its_details(services, client):
    services(database=_fails)

    health_response = client.get("/api/health")
    assert health_response.status_code == 503
    assert health_response.json() == {"ok": False}

    status_response = client.get("/api/status")
    assert status_response.status_code == 200
    assert status_response.json()["ok"] is False
    assert _errors(status_response)["database"] == "Not reachable"
    assert "hunter2" not in status_response.text


def test_a_missing_worker_does_not_make_the_api_unhealthy(services, client):
    services(replies=())

    assert _errors(client.get("/api/status"))["worker"] == "No worker answered"
    assert client.get("/api/health").status_code == 200


def test_the_worker_is_not_pinged_without_redis(services, client):
    services(redis=_fails)

    assert _errors(client.get("/api/status"))["worker"] == "Can't be checked without Redis"


def test_a_service_that_hangs_is_given_up_on(services, client, monkeypatch):
    monkeypatch.setattr(health, "CHECK_TIMEOUT_SECONDS", 0.05)
    services(database=_hangs)

    assert _errors(client.get("/api/status"))["database"] == "Not reachable"
