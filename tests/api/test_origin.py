"""Tests that other websites can't use the API through a visitor's browser."""

from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from tablesleuth.api.dependencies import get_session
from tablesleuth.main import app
from tablesleuth.services import task_updates

# In full, because the test client ignores base_url for WebSockets.
WEBSOCKET = "ws://localhost/api/ws/tasks"
OTHER_SITE = {"origin": "http://evil.example"}
SAME_SITE = {"origin": "http://localhost"}
# A website that has pointed its own name at this computer, so its origin matches the host.
REBOUND_SITE = {"origin": "http://evil.example", "host": "evil.example"}


@pytest.fixture
def client(monkeypatch, with_key):
    @asynccontextmanager
    async def subscribe():
        async def task_ids():
            yield 12

        yield task_ids()

    monkeypatch.setattr(task_updates, "subscribe", subscribe)
    app.dependency_overrides[get_session] = lambda: None
    yield TestClient(app, base_url="http://localhost", headers=with_key)
    app.dependency_overrides.clear()


def test_changes_from_another_website_are_refused(client):
    for headers in (OTHER_SITE, {"origin": "null"}):
        posted = client.post("/api/tasks/test", headers=headers)
        deleted = client.delete("/api/tasks/1", headers=headers)
        assert (posted.status_code, deleted.status_code) == (403, 403)


def test_unknown_host_names_are_refused_even_for_reading(client):
    posted = client.post("/api/tasks/test", headers=REBOUND_SITE)
    read = client.get("/api/openapi.json", headers=REBOUND_SITE)
    assert (posted.status_code, read.status_code) == (400, 400)


def test_the_app_itself_and_scripts_are_allowed(client):
    # A path that doesn't exist, so that nothing runs: 404 means the request was let through.
    for headers in (SAME_SITE, {}):
        response = client.post("/api/nothing", headers=headers)
        assert response.status_code == 404
    assert client.get("/api/openapi.json", headers=OTHER_SITE).status_code == 200


@pytest.mark.parametrize("headers", [OTHER_SITE, REBOUND_SITE], ids=["other site", "rebound"])
def test_websockets_from_another_website_are_refused(client, headers):
    with (
        pytest.raises((WebSocketDisconnect, WebSocketDenialResponse)),
        client.websocket_connect(WEBSOCKET, headers=headers),
    ):
        pass


def test_a_websocket_receives_changed_task_ids(client):
    with client.websocket_connect(WEBSOCKET, headers=SAME_SITE) as websocket:
        assert websocket.receive_json() == {"task_id": 12}
