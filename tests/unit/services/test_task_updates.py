"""Tests that a missing Redis doesn't slow down the tasks that report to it."""

import asyncio

import pytest

from tablesleuth.services import task_updates


@pytest.fixture
def tries(monkeypatch):
    """Replace Redis by one that never answers, and count the tries."""
    found = []

    class Silent:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def publish(self, channel, message):
            found.append(message)
            await asyncio.sleep(60)

    monkeypatch.setattr(task_updates.aioredis, "from_url", lambda url: Silent())
    monkeypatch.setattr(task_updates, "PUBLISH_SECONDS", 0.01)
    monkeypatch.setattr(task_updates, "_pause", task_updates._Pause())
    return found


async def test_one_failure_pauses_the_announcements(tries):
    async with asyncio.timeout(5):
        for task_id in range(100):
            await task_updates.publish(task_id)
        assert tries == ["0"]
        # The end of a task is announced anyway.
        await task_updates.publish(7, important=True)
    assert tries == ["0", "7"]


async def test_announcements_go_on_after_the_pause(tries, monkeypatch):
    monkeypatch.setattr(task_updates, "PAUSE_SECONDS", 0)
    await task_updates.publish(1)
    await task_updates.publish(2)
    assert tries == ["1", "2"]
