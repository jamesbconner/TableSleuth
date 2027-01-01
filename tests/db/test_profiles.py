"""Profiles columns as a worker does. ``tests/queries`` checks the profiles themselves."""

import json
import random
from datetime import UTC, datetime, timedelta

import pyarrow.parquet as pq
import pytest
import pytest_asyncio

from tablesleuth.services import tasks
from tablesleuth.services.profiles import steps, store
from tablesleuth.services.queries import duck, scans, subjects
from tablesleuth.services.storage import LocationRules
from tablesleuth.workers import harness
from tablesleuth.workers.profiles import _profile, _profile_file

TABLE = "/fixtures/delta/partitioned"


@pytest.fixture(scope="session", autouse=True)
def extensions():
    """DuckDB's extensions. They are only downloaded the first time."""
    duck.install_extensions()


@pytest.fixture(autouse=True)
def redis(monkeypatch):
    """A Redis that keeps what it is told, and for how long."""
    kept, expiry = {}, {}

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def hset(self, key, mapping):
            kept.setdefault(key, {}).update(mapping)

        async def expire(self, key, time):
            expiry[key] = time

        async def hgetall(self, key):
            return kept.get(key, {})

    monkeypatch.setattr(store.aioredis, "from_url", lambda _: Client())
    return kept, expiry


@pytest.fixture
def allowed(tables, monkeypatch):
    rules = LocationRules.parse(f"/fixtures={tables}")
    for module in (scans, subjects):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return tables


@pytest_asyncio.fixture
async def profile(client, sessions, allowed):
    """Profile columns. Returns the finished task, and what is kept after it."""

    async def use(address, columns, **query):
        started = await client.post(address, params=query, json={"columns": columns})
        assert started.status_code == 202, started.text
        task_id = started.json()["id"]
        await harness._run(task_id, _profile_file if "parquet" in address else _profile)
        async with sessions() as session:
            task = await tasks.get_task(session, task_id)
        return task, (await client.get(address, params=query)).json()

    return use


def _path(table_ids, version):
    return f"/api/tables/{table_ids[0]}/snapshots/{version}/profiles"


async def test_profiles_of_a_version_add_up(client, inspect, profile, table_ids, redis):
    await inspect(TABLE)
    before = (await client.get(_path(table_ids, "1"))).json()
    assert "id" in [each["name"] for each in before["columns"]]
    assert before["profiles"] == []

    task, _ = await profile(_path(table_ids, "1"), ["id"])
    assert (task.status, task.result_summary) == ("completed", {"snapshot_id": "1", "columns": 1})
    others = [each["name"] for each in before["columns"] if each["name"] != "id"][:2]
    assert len(others) == 2
    _, found = await profile(_path(table_ids, "1"), others)
    assert {each["name"] for each in found["profiles"]} == {"id", *others}
    # The time tells which ones were read together, and which ones before.
    times = {each["name"]: datetime.fromisoformat(each["read_at"]) for each in found["profiles"]}
    assert times[others[0]] == times[others[1]] > times["id"]
    # Every version has its own.
    assert (await client.get(_path(table_ids, "2"))).json()["profiles"] == []
    assert list(redis[1].values()) == [timedelta(days=7)]


async def test_old_and_unknown_profiles_are_left_out(client, inspect, profile, table_ids, redis):
    await inspect(TABLE)
    await profile(_path(table_ids, "1"), ["id"])
    [kept] = redis[0].values()
    changed = json.loads(kept["id"])
    changed["read_at"] = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    kept.update({"id": json.dumps(changed), "other": '{"name": "other"}'})
    assert (await client.get(_path(table_ids, "1"))).json()["profiles"] == []


async def test_profiles_of_a_file(inspect, profile, tables, table_ids, client):
    await inspect(TABLE)
    file = next((tables / "delta/partitioned").rglob("part-*.parquet"))
    path = f"/fixtures/{file.relative_to(tables).as_posix()}"
    # Column mapping gives it other names in the file.
    name = pq.read_schema(file).names[0]
    task, found = await profile("/api/parquet/profiles", [name], path=path, table=table_ids[0])
    assert (task.progress_message, found["columns"]) == ("Completed", [])
    assert [each["name"] for each in found["profiles"]] == [name]
    # Without the table it could be read in another way.
    alone = await client.get("/api/parquet/profiles", params={"path": path})
    assert alone.json()["profiles"] == []


async def test_the_same_request_is_one_task(client, inspect, table_ids, allowed):
    await inspect(TABLE)
    ids = [
        (await client.post(_path(table_ids, "1"), json={"columns": columns})).json()["id"]
        for columns in (["id", "x"], ["x", "id", "x"], ["x"])
    ]
    assert ids[0] == ids[1] != ids[2]


async def test_what_can_not_be_profiled(client, inspect, profile, table_ids, queue):
    await inspect(TABLE)
    task, _ = await profile(_path(table_ids, "1"), ["nothing"])
    assert (task.status, task.progress_message) == ("failed", "There is no column nothing here")
    queue.clear()
    file = "/api/parquet/profiles?path=/fixtures/a.parquet"
    for path, columns, status in (
        (_path(table_ids, "99"), ["id"], 404),
        (f"{file}&table=99", ["id"], 404),
        (_path(table_ids, "1"), [], 422),
        (_path(table_ids, "1"), ["c"] * 21, 422),
        # Longer than what the database can index.
        (_path(table_ids, "1"), ["a" * 1000, "b" * 1000, "c" * 1000], 422),
        (file, ["a" * 1000, "b" * 1000, "c" * 1000], 422),
    ):
        assert (await client.post(path, json={"columns": columns})).status_code == status, path
    assert queue == []


async def test_long_names_can_be_recorded(client, inspect, table_ids, allowed):
    """As long as allowed, with letters that don't compress."""
    await inspect(TABLE)
    letters = random.Random(1)
    names = ["".join(chr(letters.randrange(33, 126)) for _ in range(700)) for _ in range(3)]
    started = await client.post(_path(table_ids, "1"), json={"columns": names})
    assert started.status_code == 202


async def test_a_slow_profile_is_stopped(inspect, profile, table_ids, monkeypatch):
    await inspect(TABLE)

    def endless(connection, *_):
        connection.execute("SELECT sum(a.range * b.range) FROM range(9999999) a, range(9999999) b")

    monkeypatch.setattr(steps, "read_profiles", endless)
    monkeypatch.setattr(steps, "SECONDS", 1.0)
    task, _ = await profile(_path(table_ids, "1"), ["id"])
    assert (task.status, task.progress_message) == ("failed", "Stopped after 1 seconds")
