"""Reads rows as a worker does. ``tests/queries`` checks the rows themselves."""

import asyncio
import threading
import time

import pytest
import pytest_asyncio
from sqlalchemy import update

from tablesleuth.db import TrackedTable
from tablesleuth.services import kept, tasks
from tablesleuth.services.queries import duck, scans, subjects
from tablesleuth.services.samples import steps
from tablesleuth.services.storage import LocationRules
from tablesleuth.workers import harness
from tablesleuth.workers.samples import _sample, _sample_file


@pytest.fixture(scope="session", autouse=True)
def extensions():
    """DuckDB's extensions. They are only downloaded the first time."""
    duck.install_extensions()


@pytest.fixture(autouse=True)
def redis(monkeypatch):
    """A Redis that keeps what it is told, and for how long."""
    known = {}

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def set(self, key, value, ex):
            known[key] = (value, ex)

        async def get(self, key):
            return known.get(key, (None,))[0]

    monkeypatch.setattr(kept.aioredis, "from_url", lambda _: Client())
    return known


@pytest.fixture
def allowed(tables, monkeypatch):
    rules = LocationRules.parse(f"/fixtures={tables}")
    for module in (scans, subjects):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return tables


@pytest_asyncio.fixture
async def sample(client, sessions, table_ids, allowed):
    """Read rows of a snapshot of the table "orders". Returns them, or why there are none."""

    async def use(snapshot_id, **wanted):
        path = f"/api/tables/{table_ids[0]}/snapshots/{snapshot_id}/sample"
        started = await client.post(path, json=wanted or None)
        assert started.status_code == 202
        return await _finish(client, sessions, started.json()["id"], _sample)

    return use


@pytest_asyncio.fixture
async def sample_file(client, sessions, allowed):
    async def use(path, wanted=None, **query):
        started = await client.post(
            "/api/parquet/sample", params={"path": path, **query}, json=wanted
        )
        assert started.status_code == 202
        return await _finish(client, sessions, started.json()["id"], _sample_file)

    return use


async def _finish(client, sessions, task_id, work):
    await harness._run(task_id, work)
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
    if task.status != "completed":
        return task.progress_message
    found = (await client.get(f"/api/samples/{task_id}")).json()
    assert task.result_summary["rows"] == len(found["rows"])
    return found


async def test_rows_of_an_older_version(client, inspect, sample, redis):
    await inspect("/fixtures/delta/partitioned")
    found = await sample("1")
    assert len(found["rows"]) == 100
    assert {"name": "id", "type": "BIGINT", "can_show": True} in found["columns"]
    # Kept for an hour, and only in Redis.
    [(_, seconds)] = redis.values()
    assert seconds == 3600
    # The second is from an older TableSleuth.
    [key] = redis
    for earlier in ({}, {key: ('{"rows": []}', 3600)}):
        redis.clear()
        redis.update(earlier)
        gone = await client.get("/api/samples/2")
        assert (gone.status_code, gone.json()["detail"]) == (404, "These rows are no longer kept")


async def test_how_many_rows_and_which_columns(inspect, sample, sample_file, tables):
    await inspect("/fixtures/delta/partitioned")
    found = await sample("1", rows=7, columns=["id", "region", "id"])
    assert [each["name"] for each in found["columns"]] == ["id", "region"]
    assert len(found["rows"]) == 7
    assert await sample("1", columns=["none"]) == "One of these columns is not there"
    file = next((tables / "delta/compacted").glob("*.parquet"))
    path = f"/fixtures/{file.relative_to(tables).as_posix()}"
    found = await sample_file(path, {"rows": 3, "columns": ["id"]})
    assert ([each["name"] for each in found["columns"]], len(found["rows"])) == (["id"], 3)


async def test_choices_that_make_no_sense(client, inspect, table_ids, queue):
    await inspect("/fixtures/delta/partitioned")
    queue.clear()
    wanted = (
        {"rows": 0},
        {"rows": 1001},
        {"columns": []},
        {"columns": ["a\0"]},
        {"columns": [f"a long name {number}" for number in range(200)]},
    )
    for body in wanted:
        for path in (
            f"/api/tables/{table_ids[0]}/snapshots/current/sample",
            "/api/parquet/sample?path=/fixtures/a.parquet",
        ):
            assert (await client.post(path, json=body)).status_code == 422
    assert queue == []


async def test_rows_of_a_file_of_a_table(inspect, sample_file, tables, table_ids):
    await inspect("/fixtures/delta/partitioned")
    file = next((tables / "delta/partitioned").rglob("*.parquet"))
    path = f"/fixtures/{file.relative_to(tables).as_posix()}"
    alone, owned = await sample_file(path), await sample_file(path, table=table_ids[0])
    assert alone["rows"] == owned["rows"] != []


async def test_what_can_not_be_sampled(client, inspect, sample, sample_file, table_ids, queue):
    await inspect("/fixtures/delta/partitioned")
    queue.clear()
    for path, query in (
        (f"/api/tables/{table_ids[0]}/snapshots/99/sample", {}),
        ("/api/tables/99/snapshots/current/sample", {}),
        ("/api/parquet/sample", {"path": "/fixtures/a.parquet", "table": 99}),
        ("/api/parquet/sample", {"path": "é" * 1999}),
    ):
        assert (await client.post(path, params=query)).status_code == 404
    assert queue == []
    assert "doesn't exist" in await sample_file("/fixtures/none.parquet")
    assert "/elsewhere" not in await sample_file("/elsewhere/a.parquet")


async def test_a_table_that_was_replaced(sessions, inspect, sample, table_ids):
    """The version is known from the first table, but the one that is there now never had it."""
    await inspect("/fixtures/delta/partitioned")
    async with sessions() as session:
        await session.execute(
            update(TrackedTable)
            .where(TrackedTable.id == table_ids[0])
            .values(source={"kind": "path", "path": "/fixtures/delta/variant"})
        )
        await session.commit()
    assert "snapshot is gone" in await sample("5")


@pytest.fixture
def endless(monkeypatch):
    """Rows that take forever to read. Says when it started and why it stopped."""
    seen = {"started": threading.Event()}

    def read(connection, *_):
        seen["started"].set()
        try:
            connection.execute(
                "SELECT sum(a.range * b.range) FROM range(10000000) a, range(10000000) b"
            )
        except BaseException as exc:
            seen["error"] = exc
            raise

    monkeypatch.setattr(steps, "read_rows", read)
    return seen


async def test_a_slow_query_is_stopped(inspect, sample, endless, monkeypatch):
    await inspect("/fixtures/delta/partitioned")
    monkeypatch.setattr(steps, "SECONDS", 1.0)
    assert await sample("1") == "Stopped after 1 seconds"
    assert endless["error"] is not None


async def test_cancelling_stops_the_query(sessions, client, inspect, sample, endless):
    await inspect("/fixtures/delta/partitioned")
    running = asyncio.create_task(sample("1"))
    await asyncio.to_thread(endless["started"].wait, 20)
    async with sessions() as session:
        newest = (await client.get("/api/tasks?limit=1")).json()[0]["id"]
        await tasks.cancel(session, newest)
        await session.commit()
    started = time.monotonic()
    await running
    # The query itself has ended, and not only the wait for it.
    assert "error" in endless
    assert time.monotonic() - started < 10
    assert (await client.get(f"/api/tasks/{newest}")).json()["status"] == "cancelled"
