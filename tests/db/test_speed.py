"""Tests speed as a worker does. ``tests/queries`` checks what is measured."""

import pytest
import pytest_asyncio
from sqlalchemy import update

from tablesleuth.config import settings
from tablesleuth.db import Snapshot, TrackedTable
from tablesleuth.services import tasks
from tablesleuth.services.queries import duck, scans, subjects
from tablesleuth.services.storage import LocationRules
from tablesleuth.workers import harness
from tablesleuth.workers.speed import _speed_test

FIND = {"kind": "find_rows", "column": "id", "comparison": "=", "value": "5"}
FIND_INPUTS = {name: value for name, value in FIND.items() if name != "kind"}
OWN = {"kind": "own", "sql": "SELECT id FROM this_table WHERE id < 3"}
READ = {"kind": "read_column", "column": "id"}


@pytest.fixture(scope="session", autouse=True)
def extensions():
    """DuckDB's extensions. They are only downloaded the first time."""
    duck.install_extensions()


@pytest.fixture(autouse=True)
def allowed(tables, monkeypatch):
    rules = LocationRules.parse(f"/fixtures={tables}")
    for module in (scans, subjects):
        monkeypatch.setattr(module, "rules", lambda: rules)


@pytest.fixture
def address(table_ids):
    return f"/api/tables/{table_ids[0]}/speed-tests"


@pytest_asyncio.fixture
async def run(client, sessions, address):
    """Run a speed test. Returns the finished task."""

    async def use(request, before, after):
        started = await client.post(
            address, params={"before": before, "after": after}, json=request
        )
        assert started.status_code == 202, started.text
        await harness._run(started.json()["id"], _speed_test)
        async with sessions() as session:
            return await tasks.get_task(session, started.json()["id"])

    return use


async def _versions(client, table_ids):
    """The table's versions, oldest first."""
    found = await client.get(f"/api/tables/{table_ids[0]}/snapshots")
    return [each["snapshot_id"] for each in reversed(found.json()["snapshots"])]


@pytest.mark.parametrize("path", ["delta/compacted", "iceberg/v2_compacted"])
async def test_results_are_kept(client, inspect, run, table_ids, address, path):
    await inspect(f"/fixtures/{path}")
    versions = await _versions(client, table_ids)
    before, after = versions[-2], versions[-1]
    for request in (READ, FIND):
        task = await run(request, before, after)
        assert task.progress_message == "Completed"
    log = [event["message"] for event in task.event_log]
    assert log[:3] == [
        "Opening the table",
        "Running the query",
        "Find rows: id, 5 runs for each version",
    ]
    assert log[3].startswith(f"Version {before}: middle time ")
    assert log[4].startswith(f"Version {after}: middle time ")
    found = (await client.get(address)).json()
    assert [kind["name"] for kind in found["kinds"]] == [
        *("read_column", "find_rows", "group", "distinct", "range", "own")
    ]
    assert not found["own_queries"]
    assert found["runs"] == [5, 10, 20]
    newest, oldest = found["tests"]
    assert newest["inputs"] == {**FIND_INPUTS, "sql": None}
    assert oldest["inputs"] == {"column": "id", "comparison": None, "value": None, "sql": None}
    assert (newest["before"]["snapshot_id"], newest["after"]["snapshot_id"]) == (before, after)
    assert newest["engine"].startswith("DuckDB ")
    assert oldest["results"]["before"]["bytes"] > 0
    assert oldest["results"]["before"]["median_ms"] > 0
    assert "faster" in oldest["results"]


async def test_more_runs(client, sessions, inspect, run, address):
    await inspect("/fixtures/delta/compacted")
    task = await run({**READ, "runs": 10}, "0", "1")
    assert task.arguments["runs"] == "10"
    [kept] = (await client.get(address)).json()["tests"]
    assert len(kept["results"]["before"]["times_ms"]) == 10


async def test_a_task_from_before_runs_could_be_chosen(client, sessions, inspect, address):
    await inspect("/fixtures/delta/compacted")
    params = {"before": "0", "after": "1"}
    started = (await client.post(address, params=params, json=READ)).json()["id"]
    async with sessions() as session:
        task = await tasks.get_task(session, started)
        task.arguments = {name: value for name, value in task.arguments.items() if name != "runs"}
        await session.commit()
    await harness._run(started, _speed_test)
    [kept] = (await client.get(address)).json()["tests"]
    assert len(kept["results"]["before"]["times_ms"]) == 5


async def test_choice_has_the_columns_of_both(client, inspect, table_ids, address):
    await inspect("/fixtures/iceberg/v2_evolved")
    versions = await _versions(client, table_ids)
    params = {"before": versions[0], "after": versions[-1]}
    found = (await client.get(f"{address}/choice", params=params)).json()
    columns = [each["name"] for each in found["columns"]]
    assert "id" in columns
    # Added after the first version, so it can't be tested there.
    assert "note" not in columns
    assert found["before"]["snapshot_id"] == versions[0]


@pytest.mark.parametrize(
    ("request_", "says"),
    [
        ({"kind": "guess", "column": "id"}, "no such kind"),
        ({"kind": "find_rows", "column": "id"}, "needs a condition"),
        ({**FIND, "kind": "group"}, "has no condition"),
        ({**FIND, "comparison": "OR"}, "Input should be"),
        ({**READ, "value": "5"}, "comparison and a value"),
        ({"kind": "range"}, "needs a column"),
        ({**READ, "sql": "SELECT 1"}, "has no query"),
        ({"kind": "own"}, "needs a query"),
        ({**OWN, "column": "id"}, "has no column"),
        ({**OWN, "sql": "SELECT '\0'"}, "should match pattern"),
        ({**READ, "runs": 1000}, "Input should be 5, 10 or 20"),
        (
            {
                **READ,
                "column": "é" * 1000,
                "kind": "find_rows",
                "comparison": "=",
                "value": "é" * 200,
            },
            "too long",
        ),
    ],
)
async def test_wrong_requests(client, inspect, address, request_, says):
    await inspect("/fixtures/delta/compacted")
    answer = await client.post(address, params={"before": "0", "after": "1"}, json=request_)
    assert answer.status_code == 422
    assert says in answer.text


async def test_a_version_that_is_gone(client, sessions, inspect, address):
    await inspect("/fixtures/delta/compacted")
    async with sessions() as session:
        await session.execute(
            update(Snapshot).where(Snapshot.snapshot_id == "0").values(in_table=False)
        )
        await session.commit()
    answer = await client.post(address, params={"before": "0", "after": "1"}, json=READ)
    assert answer.status_code == 404
    assert "no longer has version 0" in answer.text
    missing = await client.post(address, params={"before": "0", "after": "99"}, json=READ)
    assert missing.status_code == 404


async def test_a_failed_test_keeps_nothing(client, inspect, run, address):
    await inspect("/fixtures/delta/compacted")
    task = await run({**FIND, "value": "five"}, "0", "1")
    assert task.status == "failed"
    assert task.progress_message == "The value is not one that a BIGINT column can have"
    # It is from the table.
    assert "five" not in str(task.event_log)
    assert (await client.get(address)).json()["tests"] == []


async def test_tests_of_a_replaced_table_are_not_shown(
    client, sessions, inspect, run, table_ids, address
):
    await inspect("/fixtures/delta/compacted")
    await run(READ, "1", "1")
    assert len((await client.get(address)).json()["tests"]) == 1
    await inspect("/fixtures/delta/partitioned")
    assert (await client.get(address)).json()["tests"] == []
    async with sessions() as session:
        await session.delete(await session.get(TrackedTable, table_ids[0]))
        await session.commit()
    assert (await client.get(address)).status_code == 404


@pytest.fixture
def turned_on(monkeypatch):
    monkeypatch.setattr(settings, "sql_console", True)


async def test_a_query_of_the_users_own(turned_on, client, inspect, run, address):
    await inspect("/fixtures/delta/compacted")
    task = await run(OWN, "0", "1")
    assert task.progress_message == "Completed"
    assert "Your own query, 5 runs for each version" in str(task.event_log)
    # It can have values from the table.
    assert "id < 3" not in str(task.event_log)
    found = (await client.get(address)).json()
    assert found["own_queries"]
    [kept] = found["tests"]
    assert kept["inputs"] == {"column": None, "comparison": None, "value": None, "sql": OWN["sql"]}
    assert kept["results"]["after"]["answer"] == 3


async def test_own_queries_need_the_sql_page(client, inspect, run, address, monkeypatch):
    await inspect("/fixtures/delta/compacted")
    params = {"before": "0", "after": "1"}
    answer = await client.post(address, params=params, json=OWN)
    assert (answer.status_code, answer.json()["detail"]) == (403, "The SQL console is turned off")
    # Turned off after the task was queued.
    monkeypatch.setattr(settings, "sql_console", True)
    started = (await client.post(address, params=params, json=OWN)).json()["id"]
    monkeypatch.setattr(settings, "sql_console", False)
    await harness._run(started, _speed_test)
    assert (await client.get(address)).json()["tests"] == []


@pytest.mark.parametrize(
    ("sql", "says"),
    [
        ("DELETE FROM this_table", "Only SELECT"),
        ("SELECT * FROM orders", "not one of the tables"),
        ("SELECT * FROM read_parquet('/fixtures/a.parquet')", "can't be read as a table"),
        ("SELECT getenv('PATH') FROM this_table", "not allowed here"),
        (f"SELECT id FROM this_table WHERE id IN (0{', 1' * 600})", None),
    ],
)
async def test_own_queries_are_checked_first(turned_on, client, inspect, address, sql, says):
    await inspect("/fixtures/delta/compacted")
    request = {"kind": "own", "sql": sql}
    answer = await client.post(address, params={"before": "0", "after": "1"}, json=request)
    assert answer.status_code == (422 if says else 202)
    assert (says or "") in answer.text


async def test_what_is_wrong_with_an_own_query_is_said(turned_on, client, inspect, run):
    await inspect("/fixtures/delta/compacted")
    task = await run({**OWN, "sql": "SELECT nope FROM this_table"}, "0", "1")
    assert task.status == "failed"
    assert 'Referenced column "nope" not found' in task.progress_message
    assert "delta_scan" not in task.progress_message
