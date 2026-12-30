"""Tests for task records, the harness that runs tasks, and the task endpoints."""

import asyncio

import httpx2
import pytest
import pytest_asyncio

from tablesleuth.api.dependencies import get_session
from tablesleuth.db import BackgroundTask, TaskStatus
from tablesleuth.main import app
from tablesleuth.services import tasks
from tablesleuth.workers import harness


@pytest.fixture(autouse=True)
def queue(monkeypatch):
    """Collect queued tasks instead of sending them to Redis."""
    sent = []
    monkeypatch.setattr(
        tasks.celery_app, "send_task", lambda name, args, task_id: sent.append((name, args))
    )
    return sent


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


async def _new_task(sessions) -> int:
    async with sessions() as session:
        return (await tasks.enqueue(session, "test")).id


async def _get(sessions, task_id) -> BackgroundTask:
    async with sessions() as session:
        return await tasks.get_task(session, task_id)


async def test_a_task_runs_and_reports_back(sessions, queue, published):
    async def work(run):
        await run.log("Working")
        await run.progress(1, 3, "One")
        await run.progress(2, 3, "Two")  # too soon after the first, so skipped
        await run.progress(3, 3, "Three")  # the last one is always kept
        task = await _get(sessions, task_id)
        assert (task.status, task.progress_current) == (TaskStatus.RUNNING, 3)
        return {"tables": 2}

    task_id = await _new_task(sessions)
    assert queue == [("tablesleuth.test", [task_id])]
    published.clear()
    await harness._run(task_id, work)

    task = await _get(sessions, task_id)
    assert task.status is TaskStatus.COMPLETED
    assert task.result_summary == {"tables": 2}
    assert task.completed_at is not None
    assert [event["message"] for event in task.event_log] == ["Working"]
    # Started, one log line, two progress updates, completed.
    assert published == [task_id] * 5


async def test_an_error_fails_the_task_and_is_logged(sessions):
    async def work(run):
        raise ValueError("Table has no metadata")

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)

    task = await _get(sessions, task_id)
    assert (task.status, task.progress_message) == (TaskStatus.FAILED, "Table has no metadata")
    assert task.event_log[-1]["level"] == "error"


async def test_cancelling_stops_the_work(sessions, monkeypatch):
    monkeypatch.setattr(harness, "CANCEL_CHECK_SECONDS", 0.02)
    started, stopped = asyncio.Event(), False

    async def work(run):
        nonlocal stopped
        started.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            stopped = True
            raise

    task_id = await _new_task(sessions)
    running = asyncio.create_task(harness._run(task_id, work))
    await started.wait()
    async with sessions() as session:
        await tasks.cancel(session, task_id)
    await asyncio.wait_for(running, 5)

    assert stopped
    assert (await _get(sessions, task_id)).status is TaskStatus.CANCELLED


async def test_a_task_over_the_time_limit_is_stopped(sessions, monkeypatch):
    monkeypatch.setattr(harness, "TIME_LIMIT_SECONDS", 0.05)

    task_id = await _new_task(sessions)
    await harness._run(task_id, lambda run: asyncio.sleep(30))

    task = await _get(sessions, task_id)
    assert task.status is TaskStatus.FAILED
    assert task.progress_message.startswith("Stopped after")


async def test_a_finished_or_deleted_task_is_not_run_again(sessions):
    async def work(run):
        pytest.fail("The work ran")

    task_id = await _new_task(sessions)
    async with sessions() as session:
        await tasks.cancel(session, task_id)
    await harness._run(task_id, work)
    assert (await _get(sessions, task_id)).status is TaskStatus.CANCELLED

    async with sessions() as session:
        await tasks.delete_task(session, task_id)
    await harness._run(task_id, work)


async def test_a_task_whose_worker_died_starts_again(sessions):
    async def work(run):
        return {}

    task_id = await _new_task(sessions)
    async with sessions() as session:
        await tasks.start(session, task_id)
        await tasks.set_progress(session, task_id, 7, 10, "Seven")
    await harness._run(task_id, work)

    task = await _get(sessions, task_id)
    assert (task.status, task.progress_current) == (TaskStatus.COMPLETED, 0)
    assert task.event_log[0]["message"] == "Restarted, because the worker stopped"


async def test_the_endpoints(sessions, client):
    started = await client.post("/api/tasks/test")
    assert started.status_code == 202
    assert started.json()["status"] == "pending"
    first = started.json()["id"]
    second = (await client.post("/api/tasks/test")).json()["id"]

    listed = (await client.get("/api/tasks")).json()
    assert [task["id"] for task in listed] == [second, first]
    assert "event_log" not in listed[0]
    assert len((await client.get("/api/tasks?limit=1")).json()) == 1
    assert (await client.get(f"/api/tasks/{first}")).json()["event_log"] == []

    too_early = await client.delete(f"/api/tasks/{first}")
    cancelled = await client.post(f"/api/tasks/{first}/cancel")
    cancelled_again = await client.post(f"/api/tasks/{first}/cancel")
    deleted = await client.delete(f"/api/tasks/{first}")
    assert too_early.status_code == 409
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled_again.status_code == 409
    assert deleted.status_code == 204

    for method, path in (("GET", ""), ("DELETE", ""), ("POST", "/cancel")):
        response = await client.request(method, f"/api/tasks/{first}{path}")
        assert response.status_code == 404


async def test_a_task_that_cannot_be_queued_is_marked_failed(client, monkeypatch):
    def unreachable(*args, **kwargs):
        raise ConnectionError("redis://secret")

    monkeypatch.setattr(tasks.celery_app, "send_task", unreachable)
    response = await client.post("/api/tasks/test")

    assert response.status_code == 503
    assert "secret" not in response.text
    [task] = (await client.get("/api/tasks")).json()
    assert (task["status"], task["progress_message"]) == ("failed", "Could not be queued")
