"""Checks files as a worker does. ``tests/queries`` checks what is found."""

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tablesleuth.services.queries import duck, scans, subjects
from tablesleuth.services.storage import LocationRules
from tablesleuth.workers import harness
from tablesleuth.workers.skipping import _check_file

ADDRESS = "/api/parquet/checks"


@pytest.fixture(scope="session", autouse=True)
def extensions():
    """DuckDB's extensions. They are only downloaded the first time."""
    duck.install_extensions()


@pytest.fixture
def file(tmp_path, monkeypatch):
    rules = LocationRules.parse(f"/fixtures={tmp_path}")
    for module in (scans, subjects):
        monkeypatch.setattr(module, "rules", lambda: rules)
    # A pattern, unless its name is taken literally.
    pq.write_table(pa.table({"id": range(1000)}), tmp_path / "a[1].parquet", row_group_size=500)
    pq.write_table(pa.table({"id": ["x"]}), tmp_path / "a1.parquet")
    return "/fixtures/a[1].parquet"


async def test_a_check_is_kept(client, file):
    started = await client.post(ADDRESS, params={"path": file}, json={"column": "id", "value": "7"})
    assert started.status_code == 202
    task_id = started.json()["id"]
    assert (await client.get(f"{ADDRESS}/{task_id}")).status_code == 404
    await harness._run(task_id, _check_file)
    found = (await client.get(f"{ADDRESS}/{task_id}")).json()
    assert (found["row_groups"], found["by_limits"], found["rows_left"]) == (2, 1, 500)


async def test_a_wrong_value_fails_with_a_reason(client, file):
    started = await client.post(ADDRESS, params={"path": file}, json={"column": "id", "value": "x"})
    task_id = started.json()["id"]
    await harness._run(task_id, _check_file)
    task = (await client.get(f"/api/tasks/{task_id}")).json()
    assert task["status"] == "failed"
    assert task["progress_message"] == "The value is not one that a BIGINT column can have"
    assert (await client.get(f"{ADDRESS}/{task_id}")).status_code == 404


async def test_other_tasks_are_no_checks(client, table_ids):
    started = await client.post(f"/api/tables/{table_ids[0]}/inspections")
    assert (await client.get(f"{ADDRESS}/{started.json()['id']}")).status_code == 404
    assert (await client.get(f"{ADDRESS}/999")).status_code == 404


async def test_names_that_are_too_long(client, file):
    wanted = {"column": "é" * 1000, "value": "é" * 200}
    answer = await client.post(ADDRESS, params={"path": file}, json=wanted)
    assert answer.status_code == 422
