"""Tests for the optional API key."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from starlette.websockets import WebSocketDisconnect

from tablesleuth.config import Settings, settings
from tablesleuth.main import create_app

KEY = "a-key-that-is-long-enough"
WRONG = [{}, {"x-api-key": ""}, {"x-api-key": KEY + "x"}, {"x-api-key": "\u00e9".encode("latin-1")}]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "tablesleuth_api_key", SecretStr(KEY))
    return TestClient(create_app(), base_url="http://localhost")


@pytest.mark.parametrize("headers", WRONG, ids=["none", "empty", "wrong", "not ascii"])
def test_everything_needs_the_key(client, headers):
    for path in ("/api/tasks", "/api/status", "/api/openapi.json", "/api/docs", "/api/nothing"):
        response = client.get(path, headers=headers)
        assert response.status_code == 401, path
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("ws://localhost/api/ws/tasks", headers=headers),
    ):
        pass


def test_the_right_key_is_let_through(client):
    response = client.get("/api/openapi.json", headers={"x-api-key": KEY})
    assert response.status_code == 200


def test_the_health_check_needs_no_key(client, monkeypatch):
    async def healthy():
        return []

    monkeypatch.setattr("tablesleuth.api.routes.health.check_storage", healthy)
    assert client.get("/api/health").status_code == 200


def test_there_is_no_key_by_default():
    assert Settings(_env_file=None).tablesleuth_api_key.get_secret_value() == ""


@pytest.mark.parametrize("key", ["short", 'has"quotes;and spaces', "ends-in-a-new-line\n"])
def test_an_unusable_key_is_refused_without_showing_it(key):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, tablesleuth_api_key=key)
    assert key not in str(error.value)
