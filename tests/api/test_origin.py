"""Tests that other websites can't use the API through a visitor's browser."""

from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tablesleuth.api.dependencies import get_session
from tablesleuth.main import app
from tablesleuth.services import task_updates

OTHER_SITE = {"origin": "http://evil.example"}
SAME_SITE = {"origin": "http://testserver"}


@pytest.fixture
def client(monkeypatch):
    @asynccontextmanager
    async def subscribe():
        async def task_ids():
            yield 12

        yield task_ids()

    monkeypatch.setattr(task_updates, "subscribe", subscribe)
    app.dependency_overrides[get_session] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_changes_from_another_website_are_refused(client):
    assert client.post("/api/tasks/test", headers=OTHER_SITE).status_code == 403
    assert client.delete("/api/tasks/1", headers=OTHER_SITE).status_code == 403
    assert client.post("/api/tasks/test", headers={"origin": "null"}).status_code == 403


def test_the_app_itself_and_scripts_are_allowed(client):
    # A path that doesn't exist, so that nothing runs: 404 means the request was let through.
    for headers in (SAME_SITE, {}):
        assert client.post("/api/nothing", headers=headers).status_code == 404
    assert client.get("/api/openapi.json", headers=OTHER_SITE).status_code == 200


def test_websockets_from_another_website_are_refused(client):
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/ws/tasks", headers=OTHER_SITE),
    ):
        pass


def test_a_websocket_receives_changed_task_ids(client):
    with client.websocket_connect("/api/ws/tasks", headers=SAME_SITE) as websocket:
        assert websocket.receive_json() == {"task_id": 12}
