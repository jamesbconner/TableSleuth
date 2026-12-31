"""Checks how a table's totals changed against what Spark counted at each version."""

import pytest

from tablesleuth.services.inspection import steps, store
from tests.db.test_inspections import EXPECTED, _edit, _newest


@pytest.fixture
def trend(client, table_ids):
    """Ask how the table "orders" changed."""

    async def use():
        response = await client.get(f"/api/tables/{table_ids[0]}/trend")
        assert response.status_code == 200
        return response.json()

    return use


async def test_other_branches_are_left_out(tables, inspect, trend):
    await inspect(_newest(tables, "iceberg/v2_branches"))
    spark = EXPECTED["iceberg/v2_branches"]["snapshots"]
    found = await trend()
    # The third version is only on the branch "audit".
    wanted = [spark[0], spark[1], spark[3]]
    assert [(each["snapshot_id"], each["rows"]) for each in found["points"]] == [
        (each["id"], each["rows"]) for each in wanted
    ]
    assert found["total"] == 3
    assert [each["data_files"] for each in found["points"]] == [1, 2, 3]
    sizes = [each["bytes"] for each in found["points"]]
    assert sizes == sorted(sizes)
    assert sizes[0] > 0


async def test_versions_that_the_table_dropped_still_count(tables, inspect, trend):
    path = _newest(tables, "iceberg/v1_copy_on_write")
    await inspect(path)
    before = await trend()

    def expire(metadata):
        metadata["snapshots"] = metadata["snapshots"][-1:]
        metadata["snapshot-log"] = metadata["snapshot-log"][-1:]

    _edit(tables / path.removeprefix("/fixtures/"), expire)
    await inspect(path)
    assert before["total"] == 3
    assert await trend() == before


async def test_totals_that_were_not_read_stay_empty(tables, inspect, trend, monkeypatch):
    monkeypatch.setattr(steps, "VERSIONS_AT_ONCE", 2)
    await inspect("/fixtures/delta/v2_checkpoints")
    points = (await trend())["points"]
    assert [int(each["snapshot_id"]) for each in points] == list(range(6))
    assert [each["bytes"] is None for each in points] == [True] * 4 + [False] * 2


async def test_a_long_history_keeps_the_newest(tables, inspect, trend, monkeypatch):
    monkeypatch.setattr(store, "TREND_LIMIT", 2)
    await inspect("/fixtures/delta/v2_checkpoints")
    found = await trend()
    assert (found["total"], [each["snapshot_id"] for each in found["points"]]) == (6, ["4", "5"])


async def test_without_an_inspection(client, table_ids, trend):
    assert await trend() == {"total": 0, "points": []}
    assert (await client.get("/api/tables/999999/trend")).status_code == 404
