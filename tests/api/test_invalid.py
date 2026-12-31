"""Tests that requests which make no sense get an answer instead of a crash."""

from fastapi.testclient import TestClient
from sqlalchemy.exc import DataError

from tablesleuth.main import app, create_app


def test_an_invalid_request_is_explained_without_its_value(with_key):
    client = TestClient(app, base_url="http://localhost", headers=with_key)
    # Python's parser takes this number, but no answer in JSON can have it.
    answer = client.put(
        "/api/limits",
        content='{"changes": 1e999, "x": "secret"}',
        headers={"Content-Type": "application/json"},
    )
    assert answer.status_code == 422
    assert answer.json()["detail"][0]["msg"]
    assert "secret" not in answer.text


def test_a_value_that_the_database_refuses_is_explained(with_key):
    broken = create_app()

    @broken.get("/api/broken")
    async def fail() -> None:
        raise DataError("SELECT secret", {}, ValueError("secret"))

    answer = TestClient(broken, base_url="http://localhost", headers=with_key).get("/api/broken")
    assert answer.status_code == 422
    assert "too large" in answer.json()["detail"]
    assert "secret" not in answer.text
