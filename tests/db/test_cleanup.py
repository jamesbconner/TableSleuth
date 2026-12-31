"""Tests for removing old tasks."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, select

from tablesleuth.config import settings
from tablesleuth.db import BackgroundTask, Inspection, TaskStatus
from tablesleuth.services import cleanup


@pytest.fixture
def add(sessions):
    """Add a task that ended some days ago, and return its id."""
    numbers = iter(range(1000))

    async def use(days, status=TaskStatus.COMPLETED, table_id=None, kind="inspect"):
        ended = datetime.now(UTC) - timedelta(days=days)
        active = status in (TaskStatus.PENDING, TaskStatus.RUNNING)
        async with sessions() as session:
            task_id = await session.scalar(
                insert(BackgroundTask)
                .values(
                    celery_task_id=str(next(numbers)),
                    task_type=kind,
                    table_id=table_id,
                    status=status,
                    created_at=ended,
                    completed_at=None if active else ended,
                )
                .returning(BackgroundTask.id)
            )
            await session.commit()
        return task_id

    return use


async def _left(sessions):
    async with sessions() as session:
        return set(await session.scalars(select(BackgroundTask.id)))


async def test_only_old_tasks_that_have_ended_are_removed(sessions, add):
    for status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
        await add(91, status)
    kept = {await add(89), await add(400, TaskStatus.RUNNING), await add(400, TaskStatus.PENDING)}
    async with sessions() as session:
        assert await cleanup.remove_old_tasks(session, 90) == 3
    assert await _left(sessions) == kept


async def test_the_newest_result_of_each_kind_stays_for_every_table(sessions, add, table_ids):
    first, second = table_ids
    await add(300, table_id=first, kind="find_unused_files")
    kept = {
        await add(200, table_id=first, kind="find_unused_files"),
        await add(200, table_id=first),
        await add(200, table_id=second),
    }
    # A failed one has no result to show.
    await add(100, TaskStatus.FAILED, first, "find_unused_files")
    async with sessions() as session:
        assert await cleanup.remove_old_tasks(session, 90) == 2
    assert await _left(sessions) == kept


async def test_the_history_of_inspections_stays(sessions, add, table_ids):
    task_id, _ = await add(200, table_id=table_ids[0]), await add(100, table_id=table_ids[0])
    now = datetime.now(UTC)
    async with sessions() as session:
        session.add(
            Inspection(
                table_id=table_ids[0],
                task_id=task_id,
                result="complete",
                missing=[],
                new_snapshots=0,
                started_at=now,
                finished_at=now,
            )
        )
        await session.commit()
        await cleanup.remove_old_tasks(session, 90)
    async with sessions() as session:
        [inspection] = await session.scalars(select(Inspection))
    assert inspection.task_id is None


async def test_it_goes_on_after_an_error_and_can_be_turned_off(sessions, add, monkeypatch):
    await add(91)
    monkeypatch.setattr(settings, "tasks_kept_days", 0)
    await asyncio.wait_for(cleanup.keep_clean(sessions), 5)
    assert len(await _left(sessions)) == 1

    monkeypatch.setattr(settings, "tasks_kept_days", 90)
    monkeypatch.setattr(cleanup, "EVERY_SECONDS", 0)
    tries = 0
    remove = cleanup.remove_old_tasks

    async def fails_first(session, days):
        nonlocal tries
        tries += 1
        if tries == 1:
            raise ConnectionError
        return await remove(session, days)

    monkeypatch.setattr(cleanup, "remove_old_tasks", fails_first)
    running = asyncio.create_task(cleanup.keep_clean(sessions))
    async with asyncio.timeout(5):
        while await _left(sessions):
            await asyncio.sleep(0.01)
    running.cancel()
