"""Tests for task records, the harness that runs tasks, and the task endpoints."""

import asyncio
import re

import pytest
from sqlalchemy import text

from tablesleuth.db import BackgroundTask, TaskStatus
from tablesleuth.services import library, tasks
from tablesleuth.services.lost_tasks import SAME_ALLOWED, LostTaskWatch
from tablesleuth.workers import harness


async def _new_task(sessions) -> int:
    async with sessions() as session:
        return (await tasks.enqueue(session, "test")).id


async def _get(sessions, task_id) -> BackgroundTask:
    async with sessions() as session:
        return await tasks.get_task(session, task_id)


async def test_a_task_runs_and_reports_back(sessions, queue, published):
    async def work(run):
        await run.log("Working")
        await run.progress(1, 3, "Reading")
        await run.progress(2, 3, "Reading")  # too soon after the first, so skipped
        await run.progress(3, 3, "Reading")  # the last one is always kept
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
    *steps, last = [event["message"] for event in task.event_log]
    assert steps == ["Working", "Reading"]
    assert re.fullmatch(r"Completed in \d+\.\d seconds", last)
    # Started, three log lines, two progress updates, completed.
    assert published == [task_id] * 7


async def test_a_new_step_is_never_skipped(sessions):
    async def work(run):
        await run.progress(0, 9, "Opening")
        await run.progress(1, 9, "Reading")
        task = await _get(sessions, task_id)
        assert (task.progress_current, task.progress_message) == (1, "Reading")
        return {}

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)
    task = await _get(sessions, task_id)
    assert [event["message"] for event in task.event_log][:2] == ["Opening", "Reading"]


@pytest.mark.parametrize(("fails", "expected"), [(False, 12), (True, 11)])
async def test_only_a_completed_task_has_full_progress(sessions, fails, expected):
    """The last report says which step is going on, so it is below the total."""

    async def work(run):
        await run.progress(11, 12, "Reading")
        if fails:
            raise harness.TaskFailedError("Not reachable")
        return {}

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)
    task = await _get(sessions, task_id)
    assert (task.progress_current, task.progress_total) == (expected, 12)


async def test_an_error_fails_the_task_and_is_logged(sessions):
    async def work(run):
        raise harness.TaskFailedError("Table has no metadata")

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)

    task = await _get(sessions, task_id)
    assert (task.status, task.progress_message) == (TaskStatus.FAILED, "Table has no metadata")
    assert task.event_log[-1]["level"] == "error"


async def test_the_text_of_an_unexpected_error_is_not_shown(sessions):
    async def work(run):
        raise ValueError("s3://secret")

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)

    task = await _get(sessions, task_id)
    assert task.status is TaskStatus.FAILED
    assert "secret" not in task.progress_message + str(task.event_log)


async def test_a_full_disk_is_named(sessions):
    async def work(run):
        async with run.sessions() as session:
            await session.execute(
                text("DO $$ BEGIN RAISE EXCEPTION USING ERRCODE = '53100'; END $$")
            )

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)
    assert (await _get(sessions, task_id)).progress_message == harness.DISK_FULL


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


async def _enqueue_for(sessions, table_id, task_type="test") -> int:
    async with sessions() as session:
        return (await tasks.enqueue(session, task_type, table_id)).id


async def test_a_table_has_one_active_task_of_each_type(sessions, queue, table_ids):
    orders, items = table_ids
    # At the same time, so that the database has to decide.
    first = await asyncio.gather(*(_enqueue_for(sessions, orders) for _ in range(5)))
    assert len(set(first)) == 1
    others = {await _enqueue_for(sessions, items), await _enqueue_for(sessions, orders, "other")}
    assert len(others | set(first)) == 3
    assert len(queue) == 3

    async with sessions() as session:
        await tasks.cancel(session, first[0])
    again = await _enqueue_for(sessions, orders)
    assert again not in others | set(first)


async def test_tasks_say_which_table_they_are_about(sessions, client, table_ids):
    task_id = await _enqueue_for(sessions, table_ids[0])
    await _new_task(sessions)
    without, about_orders = (await client.get("/api/tasks")).json()
    assert (without["table_id"], without["table_name"]) == (None, None)
    assert (about_orders["table_id"], about_orders["table_name"]) == (table_ids[0], "orders")
    assert (await client.get(f"/api/tasks/{task_id}")).json()["table_name"] == "orders"


async def test_removing_a_table_stops_its_task(sessions, monkeypatch, published, table_ids):
    monkeypatch.setattr(harness, "CANCEL_CHECK_SECONDS", 0.02)
    started = asyncio.Event()

    async def work(run):
        started.set()
        await asyncio.sleep(30)

    task_id = await _enqueue_for(sessions, table_ids[0])
    running = asyncio.create_task(harness._run(task_id, work))
    await started.wait()
    published.clear()
    async with sessions() as session:
        await library.remove_table(session, table_ids[0])
    await asyncio.wait_for(running, 5)
    assert published == [task_id]
    with pytest.raises(tasks.TaskNotFoundError):
        await _get(sessions, task_id)


async def test_a_task_whose_worker_disappeared_is_marked_failed(sessions, published):
    task_id, waiting = await _new_task(sessions), await _new_task(sessions)
    async with sessions() as session:
        await tasks.start(session, task_id)
    published.clear()
    watch = LostTaskWatch(sessions)
    for _ in range(SAME_ALLOWED):
        await watch.look()
    assert (await _get(sessions, task_id)).status is TaskStatus.RUNNING

    await watch.look()
    task = await _get(sessions, task_id)
    assert (task.status, task.completed_at is None) == (TaskStatus.FAILED, False)
    assert task.event_log[-1]["message"] == "The worker stopped before the task was done"
    assert published == [task_id]
    # It is still in the queue.
    assert (await _get(sessions, waiting)).status is TaskStatus.PENDING


async def test_a_waiting_task_that_the_queue_no_longer_has_is_lost(sessions, monkeypatch):
    kept, lost = await _new_task(sessions), await _new_task(sessions)
    kept_id = (await _get(sessions, kept)).celery_task_id

    async def queued():
        return f'{{"headers": {{"id": "{kept_id}"}}}}'

    monkeypatch.setattr(tasks, "queued", queued)
    watch = LostTaskWatch(sessions)
    for _ in range(SAME_ALLOWED):
        await watch.look()
    assert (await _get(sessions, lost)).status is TaskStatus.PENDING
    await watch.look()
    task = await _get(sessions, lost)
    assert task.status is TaskStatus.FAILED
    assert task.progress_message.startswith("The queue was lost")
    assert (await _get(sessions, kept)).status is TaskStatus.PENDING


async def test_waiting_tasks_are_not_lost_while_the_queue_can_not_be_asked(sessions, monkeypatch):
    waiting = await _new_task(sessions)

    async def queued():
        raise ConnectionError

    monkeypatch.setattr(tasks, "queued", queued)
    watch = LostTaskWatch(sessions)
    for _ in range(3 * SAME_ALLOWED):
        await watch.look()
    assert (await _get(sessions, waiting)).status is TaskStatus.PENDING


async def test_a_task_that_gives_signs_of_life_is_not_lost(sessions):
    task_id = await _new_task(sessions)
    async with sessions() as session:
        await tasks.start(session, task_id)
    watch = LostTaskWatch(sessions)
    for look in range(3 * SAME_ALLOWED):
        await watch.look()
        if look % SAME_ALLOWED == SAME_ALLOWED - 1:
            async with sessions() as session:
                await tasks.send_heartbeat(session, task_id)
    assert (await _get(sessions, task_id)).status is TaskStatus.RUNNING


async def test_a_sign_that_arrives_just_in_time_counts(sessions):
    task_id = await _new_task(sessions)
    async with sessions() as session:
        await tasks.start(session, task_id)
        old_sign = (await tasks.get_task(session, task_id)).heartbeat_at
        await tasks.send_heartbeat(session, task_id)
        assert not await tasks.fail_lost(session, task_id, TaskStatus.RUNNING, old_sign)
    assert (await _get(sessions, task_id)).status is TaskStatus.RUNNING


async def test_a_running_task_gives_signs_of_life(sessions, monkeypatch):
    monkeypatch.setattr(harness, "HEARTBEAT_SECONDS", 0.02)
    signs = set()

    async def work(run):
        async with asyncio.timeout(5):
            while len(signs) < 3:
                signs.add((await _get(sessions, task_id)).heartbeat_at)
        return {}

    task_id = await _new_task(sessions)
    await harness._run(task_id, work)
    assert (await _get(sessions, task_id)).status is TaskStatus.COMPLETED


async def test_the_watch_goes_on_after_an_error(monkeypatch):
    looks = 0

    async def look():
        nonlocal looks
        looks += 1
        raise ConnectionError

    monkeypatch.setattr("tablesleuth.services.lost_tasks.LOOK_SECONDS", 0)
    watch = LostTaskWatch(None)
    monkeypatch.setattr(watch, "look", look)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(watch.run(), 0.05)
    assert looks > 1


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


async def test_tasks_are_found_by_status_and_type(sessions, client, table_ids):
    async def search(**query):
        response = await client.get("/api/tasks/search", params=query)
        assert response.status_code == 200, response.text
        found = response.json()
        return found["total"], [task["id"] for task in found["tasks"]]

    assert await search() == (0, [])
    ids = [await _enqueue_for(sessions, table_ids[0], name) for name in ("test", "inspect")]
    ids.append(await _enqueue_for(sessions, table_ids[1], "inspect"))
    async with sessions() as session:
        await tasks.cancel(session, ids[1])

    assert await search() == (3, ids[::-1])
    assert await search(limit=2) == (3, [ids[2], ids[1]])
    assert await search(limit=2, offset=2) == (3, [ids[0]])
    assert await search(limit=2, offset=4) == (3, [])
    assert await search(task_type="inspect") == (2, [ids[2], ids[1]])
    assert await search(status="cancelled") == (1, [ids[1]])
    assert await search(status="pending", task_type="inspect") == (1, [ids[2]])
    assert await search(status="failed") == (0, [])
    for wrong in ({"status": "other"}, {"offset": -1}, {"offset": 2**63}, {"limit": 0}):
        assert (await client.get("/api/tasks/search", params=wrong)).status_code == 422


async def test_a_task_that_cannot_be_queued_is_marked_failed(client, monkeypatch):
    def unreachable(*args, **kwargs):
        raise ConnectionError("redis://secret")

    monkeypatch.setattr(tasks.celery_app, "send_task", unreachable)
    response = await client.post("/api/tasks/test")

    assert response.status_code == 503
    assert "secret" not in response.text
    [task] = (await client.get("/api/tasks")).json()
    assert (task["status"], task["progress_message"]) == ("failed", "Could not be queued")
