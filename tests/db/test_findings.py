"""Follows findings through inspections of tables that Spark compacted."""

import re
import shutil

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake
from sqlalchemy import select, update

from tablesleuth.db import Finding, TrackedTable
from tablesleuth.schemas.tables import CatalogSource
from tablesleuth.services import findings
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.inspection import steps


@pytest.fixture
def show(client, table_ids):
    """Return what is wrong with the table "orders", as the page gets it."""

    async def use():
        return (await client.get(f"/api/tables/{table_ids[0]}/findings")).json()

    return use


def _states(shown):
    return {each["rule"]: each["state"] for each in shown["findings"]}


def _go_back(table, commits):
    """Take a table back to an older state, and return how to bring it forward again."""
    aside = table.parent / "aside"
    aside.mkdir()
    for commit in commits:
        for file in list(table.glob(commit)):
            shutil.move(file, aside / file.name)
    folder = table / commits[0].split("/")[0]

    def forward():
        for file in aside.iterdir():
            shutil.move(file, folder / file.name)

    return forward


@pytest.mark.parametrize(
    ("name", "newer", "command"),
    [
        (
            "delta/compacted",
            ["_delta_log/*3.*"],
            r"REORG TABLE delta\.`/fixtures/delta/compacted` APPLY \(PURGE\)",
        ),
        # These have no name in Spark when they are opened by path.
        ("iceberg/v2_compacted", ["metadata/v[45].metadata.json"], None),
    ],
)
async def test_compacting_resolves_findings(tables, inspect, show, name, newer, command):
    assert (await show()) == {"checked_at": None, "unchecked": [], "findings": []}
    compact = _go_back(tables / name, newer)
    await inspect(f"/fixtures/{name}")
    before = await show()
    assert _states(before) == {"deleted_rows": "open", "small_files": "open"}
    assert before["checked_at"] is not None
    # The worse one is first.
    assert [each["level"] for each in before["findings"]] == ["medium", "low"]
    deleted, small = [each["content"] for each in before["findings"]]
    assert deleted["evidence"][0]["value"] == pytest.approx(0.2)
    assert [each["value"] for each in small["evidence"]] == [24, 24, 1]
    if command is None:
        assert deleted["command"] is None
    else:
        assert re.fullmatch(command, deleted["command"])

    compact()
    await inspect(f"/fixtures/{name}")
    after = await show()
    assert _states(after) == {"deleted_rows": "resolved", "small_files": "resolved"}
    assert all(each["resolved_at"] for each in after["findings"])
    assert {each["id"] for each in after["findings"]} == {each["id"] for each in before["findings"]}


async def test_commands_for_athena(tables, inspect, show, monkeypatch):
    source = CatalogSource(kind="catalog", catalog="glue", namespace=["sales"], table="orders")
    make = findings.athena_commands
    monkeypatch.setattr(
        findings,
        "athena_commands",
        # The test tables are in no catalog.
        lambda _, version, in_glue: make(source, version, in_glue=not in_glue),
    )
    _go_back(tables / "iceberg/v2_compacted", ["metadata/v[45].metadata.json"])
    await inspect("/fixtures/iceberg/v2_compacted")
    commands = [each["content"]["athena"] for each in (await show())["findings"]]
    assert [each["text"] for each in commands] == [
        "OPTIMIZE sales.orders REWRITE DATA USING BIN_PACK"
    ] * 2
    assert commands[0]["note"] != commands[1]["note"]


async def test_maintaining_an_iceberg_table_resolves_findings(tables, inspect, show):
    """Spark computed statistics and expired snapshots, with the commands that are suggested."""
    table = tables / "iceberg/v2_maintained"
    maintain = _go_back(table, ["metadata/v2[23].metadata.json"])
    await inspect("/fixtures/iceberg/v2_maintained")
    before = await show()
    assert before["unchecked"] == []
    assert _states(before) == {"old_snapshots": "open", "outdated_statistics": "open"}
    numbers = {
        each["rule"]: [one["value"] for one in each["content"]["evidence"]]
        for each in before["findings"]
    }
    # Spark then left five: the current one, the tag's and three of the branch.
    assert numbers["old_snapshots"][:2] == [17, 12]
    assert numbers["outdated_statistics"][0] == 1200

    maintain()
    await inspect("/fixtures/iceberg/v2_maintained")
    after = await show()
    assert _states(after) == {"old_snapshots": "resolved", "outdated_statistics": "resolved"}


async def test_columns_without_limits_are_found(tables, inspect, show):
    path = tables / "delta/limits"
    settings = {"delta.dataSkippingNumIndexedCols": "1"}
    for number in range(10):
        data = pa.table({"id": [number], "note": ["x"]})
        write_deltalake(path, data, mode="append", configuration=settings)
    await inspect("/fixtures/delta/limits")
    shown = await show()
    [finding] = [each for each in shown["findings"] if each["rule"] == "without_limits"]
    assert finding["level"] == "low"
    assert [each["value"] for each in finding["content"]["evidence"]] == [10, 2, 1, "note"]


async def test_many_manifests_are_found(client, tables, inspect, show):
    limits = {"removable_manifests": [10, 20, 30]}
    assert (await client.put("/api/limits", json={"limits": limits})).status_code == 200
    await inspect("/fixtures/iceberg/v2_maintained")
    [finding] = [each for each in (await show())["findings"] if each["rule"] == "many_manifests"]
    # Spark's rewrite_manifests left two as well. They list one file that is still there.
    assert [each["value"] for each in finding["content"]["evidence"]] == [17, 2, 1]


async def test_equality_deletes_are_found(tables, inspect, show):
    await inspect("/fixtures/iceberg/v2_equality_deletes")
    assert _states(await show()) == {"equality_deletes": "open"}


@pytest.fixture
def old_delta(tables):
    """Take the Delta table back to where it has both findings."""
    return _go_back(tables / "delta/compacted", ["_delta_log/*3.*"])


async def test_vacuum_resolves_unused_files(tables, inspect, show):
    """Spark's VACUUM ran on this table, so its unused files are put back first."""
    table = tables / "delta/clustered"
    unused = DeltaTable(table).vacuum(dry_run=True)
    for name in unused:
        (table / name).write_bytes(b"x" * 50_000)
    await inspect("/fixtures/delta/clustered")
    before = await show()
    assert before["unchecked"] == []
    [found] = [each for each in before["findings"] if each["rule"] == "unused_files"]
    assert [each["value"] for each in found["content"]["evidence"][:2]] == [
        len(unused),
        len(unused) * 50_000,
    ]
    for name in unused:
        (table / name).unlink()
    await inspect("/fixtures/delta/clustered")
    assert _states(await show())["unused_files"] == "resolved"


async def _change(client, finding, **body):
    answer = await client.patch(f"/api/findings/{finding['id']}", json=body)
    assert answer.status_code == 200
    return answer.json()


async def test_a_dismissed_finding_stays_dismissed(client, inspect, show, old_delta, tables):
    await inspect("/fixtures/delta/compacted")
    small = next(each for each in (await show())["findings"] if each["rule"] == "small_files")
    dismissed = await _change(client, small, dismissed=True, note="  Too small to matter ")
    assert (dismissed["state"], dismissed["note"]) == ("dismissed", "Too small to matter")
    await inspect("/fixtures/delta/compacted")
    shown = await show()
    assert _states(shown) == {"deleted_rows": "open", "small_files": "dismissed"}
    # It is resolved like any other, and if it returns it is still dismissed.
    old_delta()
    await inspect("/fixtures/delta/compacted")
    assert _states(await show())["small_files"] == "resolved"
    (tables / "delta/aside").rmdir()
    _go_back(tables / "delta/compacted", ["_delta_log/*3.*"])
    await inspect("/fixtures/delta/compacted")
    assert _states(await show()) == {"deleted_rows": "open", "small_files": "dismissed"}

    restored = await _change(client, small, dismissed=False)
    assert (restored["state"], restored["note"]) == ("open", None)


async def test_a_dismissed_finding_returns_when_it_gets_worse(
    client, sessions, inspect, show, old_delta
):
    await inspect("/fixtures/delta/compacted")
    for finding in (await show())["findings"]:
        await _change(client, finding, dismissed=True)
    # As if both had been low when they were dismissed.
    async with sessions() as session:
        await session.execute(update(Finding).values(dismissed_level="low"))
        await session.commit()
    await inspect("/fixtures/delta/compacted")
    assert _states(await show()) == {"deleted_rows": "open", "small_files": "dismissed"}


async def test_an_incomplete_inspection_resolves_nothing(inspect, show, old_delta, monkeypatch):
    await inspect("/fixtures/delta/compacted")
    old_delta()

    async def fail(*_):
        raise ConnectionFailedError("Storage did not answer")

    with monkeypatch.context() as patched:
        patched.setattr(steps, "_keep_files", fail)
        await inspect("/fixtures/delta/compacted")
    shown = await show()
    assert set(_states(shown).values()) == {"open"}
    assert {"title": "Small files", "reason": "The list of files could not be read"} in shown[
        "unchecked"
    ]
    await inspect("/fixtures/delta/compacted")
    shown = await show()
    assert (set(_states(shown).values()), shown["unchecked"]) == ({"resolved"}, [])


async def test_another_table_under_the_same_name_starts_anew(
    sessions, inspect, show, old_delta, table_ids
):
    await inspect("/fixtures/delta/compacted")
    async with sessions() as session:
        table = await session.get(TrackedTable, table_ids[0])
        table.report = {**table.report, "table_id": "another"}
        await session.commit()
    assert (await show())["findings"] == []
    async with sessions() as session:
        assert len((await session.scalars(select(Finding))).all()) == 2


async def test_what_does_not_exist(client):
    assert (await client.get("/api/tables/99/findings")).status_code == 404
    for body in ({"dismissed": True}, {"dismissed": False}):
        assert (await client.patch("/api/findings/99", json=body)).status_code == 404
    assert (await client.patch("/api/findings/1", json={"level": "low"})).status_code == 422
