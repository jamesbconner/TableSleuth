"""Runs queries from the console as a worker does. ``tests/console`` checks what is refused."""

import json

import pytest
import pytest_asyncio

from tablesleuth.config import settings
from tablesleuth.db import ConsoleQuery
from tablesleuth.services import kept, tasks
from tablesleuth.services.console import answer, steps
from tablesleuth.workers import harness
from tablesleuth.workers.console import _run_query
from tests.db.test_inspections import EXPECTED
from tests.db.test_samples import allowed, extensions, redis

__all__ = ["allowed", "extensions", "redis"]

UPGRADED = "iceberg/v3_upgraded"
ONLY_SELECT = "Only SELECT is allowed here, without PIVOT or EXPLAIN"


@pytest.fixture(autouse=True)
def turned_on(monkeypatch):
    monkeypatch.setattr(settings, "sql_console", True)


def _versions(name):
    return [each["id"] for each in EXPECTED[name]["snapshots"]]


@pytest_asyncio.fixture
async def ask(client, sessions, allowed, table_ids):
    """Run a query on versions of the table "orders", by their names in the query."""

    async def use(sql, **versions):
        tables = [
            {"name": name, "table_id": table_ids[0], "snapshot_id": version}
            for name, version in versions.items()
        ]
        started = await client.post("/api/console/queries", json={"sql": sql, "tables": tables})
        assert started.status_code == 202, started.text
        task_id = started.json()["id"]
        await harness._run(task_id, _run_query)
        async with sessions() as session:
            task = await tasks.get_task(session, task_id)
        response = await client.get(f"/api/console/results/{task_id}")
        return task, response.json() if response.status_code == 200 else None

    return use


async def test_two_versions_side_by_side(inspect, ask, redis):
    await inspect(f"/fixtures/{UPGRADED}")
    first, middle, last = _versions(UPGRADED)
    task, found = await ask(
        "SELECT count(a.id), count(b.id), sum(c.id) FROM a "
        "LEFT JOIN b USING (id) LEFT JOIN c USING (id)",
        a=first,
        b=middle,
        c=last,
    )
    rows = {each["id"]: each for each in EXPECTED[UPGRADED]["snapshots"]}
    assert found["rows"] == [
        [str(rows[first]["rows"]), str(rows[middle]["rows"]), str(rows[last]["sum_id"])]
    ]
    assert (task.status, task.result_summary) == ("completed", {"rows": 1})
    assert (found["more_rows"], found["error"]) == (False, None)
    [(_, seconds)] = redis.values()
    assert seconds == 3600


async def test_a_delta_table(inspect, ask):
    await inspect("/fixtures/delta/partitioned")
    _, found = await ask("SELECT * FROM t ORDER BY id DESC LIMIT 2", t="1")
    assert len(found["rows"]) == 2
    index = [each["name"] for each in found["columns"]].index("id")
    first, second = (int(row[index]) for row in found["rows"])
    assert first > second


async def test_columns_with_one_name_and_many_rows(ask, monkeypatch):
    _, found = await ask("SELECT 1 a, 2 a, range FROM range(5000) ORDER BY range DESC")
    assert [each["name"] for each in found["columns"]] == ["a", "a_1", "range"]
    assert len(found["rows"]) == 1000
    assert found["rows"][0][2] == "4999"
    assert found["more_rows"] is True
    _, found = await ask("SELECT range FROM range(1000)")
    assert (len(found["rows"]), found["more_rows"]) == (1000, False)
    monkeypatch.setattr(answer, "CHARACTERS", 30)
    _, found = await ask("SELECT repeat('x', 10) FROM range(9)")
    assert (len(found["rows"]), found["more_rows"]) == (3, True)


async def test_reasons_of_duckdb_are_not_stored(ask):
    """They can repeat values of a table, so only what is kept for an hour has them."""
    task, found = await ask("SELECT CAST('a value' AS INTEGER)")
    assert (task.status, task.progress_message) == (
        "failed",
        "DuckDB could not run this query",
    )
    assert "a value" in found["error"]
    assert "LINE" not in found["error"]
    assert "a value" not in json.dumps([task.event_log, task.result_summary])
    _, found = await ask("SELECT nope FROM range(3)")
    assert '"nope" not found' in found["error"]


async def test_too_much_memory_and_time(ask, monkeypatch):
    monkeypatch.setattr(settings, "duckdb_memory_limit", "50MB")
    task, found = await ask("SELECT list(a.range) FROM range(100000) a, range(1000) b")
    assert "DUCKDB_MEMORY_LIMIT" in task.progress_message
    assert found is None
    monkeypatch.setattr(steps, "SECONDS", 1)
    task, _ = await ask(
        "WITH RECURSIVE t AS (SELECT 1 n UNION ALL SELECT n + 1 FROM t) SELECT max(n) FROM t"
    )
    assert task.progress_message == "Stopped after 1 seconds"


async def test_the_worker_checks_too(sessions, allowed):
    """Whatever put the query into the database."""
    async with sessions() as session:
        session.add(ConsoleQuery(sql="COPY (SELECT 1) TO '/tables/x'", tables=[]))
        await session.commit()
        task_id = (await tasks.enqueue(session, steps.RUN_QUERY, None, {"query_id": "1"})).id
    await harness._run(task_id, _run_query)
    async with sessions() as session:
        task = await tasks.get_task(session, task_id)
    assert (task.status, task.progress_message) == ("failed", ONLY_SELECT)


async def test_what_is_refused_at_once(client, inspect, table_ids, queue):
    await inspect(f"/fixtures/{UPGRADED}")
    queue.clear()
    version = _versions(UPGRADED)[0]
    table = {"name": "t", "table_id": table_ids[0], "snapshot_id": version}
    for sql, chosen, status in (
        ("DROP TABLE t", [table], 422),
        ("SELECT * FROM other", [table], 422),
        ("SELECT 1", [table, {**table, "name": "T"}], 422),
        ("SELECT 1", [{**table, "name": 'x"; DROP'}], 422),
        ("SELECT '\x00'", [], 422),
        ("SELECT 1" + " " * 20_000, [], 422),
        ("SELECT 1", [{**table, "table_id": 99}], 404),
        ("SELECT 1", [{**table, "snapshot_id": "99"}], 404),
    ):
        answered = await client.post("/api/console/queries", json={"sql": sql, "tables": chosen})
        assert answered.status_code == status, sql
    assert queue == []
    assert (await client.get("/api/console")).json()["queries"] == []


async def test_only_the_last_queries_are_kept(client, monkeypatch):
    monkeypatch.setattr(steps, "SHOWN", 2)
    for number in range(4):
        sent = {"sql": f"SELECT {number}", "tables": []}
        assert (await client.post("/api/console/queries", json=sent)).status_code == 202
    found = (await client.get("/api/console")).json()
    assert [each["sql"] for each in found["queries"]] == ["SELECT 3", "SELECT 2"]
    assert (found["enabled"], found["rows"], found["seconds"]) == (True, 1000, 120)


async def test_turned_off(client, ask, monkeypatch):
    task, _ = await ask("SELECT 1")
    path = f"/api/console/results/{task.id}"
    assert (await client.get(path)).status_code == 200
    sent = {"sql": "SELECT 1", "tables": []}
    waiting = (await client.post("/api/console/queries", json=sent)).json()["id"]
    monkeypatch.setattr(settings, "sql_console", False)
    assert (await client.post("/api/console/queries", json=sent)).status_code == 403
    assert (await client.get(path)).status_code == 404
    found = (await client.get("/api/console")).json()
    assert (found["enabled"], found["queries"]) == (False, [])
    # Also for what was already waiting.
    await harness._run(waiting, _run_query)
    assert (await client.get(f"/api/tasks/{waiting}")).json()["progress_message"] == (
        "The SQL console is turned off"
    )


def test_off_unless_turned_on(monkeypatch):
    monkeypatch.delenv("SQL_CONSOLE", raising=False)
    assert type(settings)(_env_file=None).sql_console is False
    assert kept.KEEP_SECONDS == 3600
