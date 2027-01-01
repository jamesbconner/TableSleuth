"""The limits and the dashboard, through the API."""

import pytest
from sqlalchemy import insert, update

from tablesleuth.db import AppSetting, Finding, TrackedTable
from tablesleuth.services.findings import KINDS, Limits, load_limits


@pytest.fixture
def save(client):
    """Replace the limits, and return the answer."""

    async def use(**limits):
        return await client.put("/api/limits", json={"limits": limits})

    return use


async def _values(client):
    shown = (await client.get("/api/limits")).json()
    return {each["name"]: each["values"] for each in shown}


async def test_every_limit_can_be_changed(client):
    assert set(KINDS) == set(Limits.__dataclass_fields__)
    shown = (await client.get("/api/limits")).json()
    assert [each["name"] for each in shown] == list(KINDS)
    for each in shown:
        assert each["values"] == each["defaults"]
        assert len(each["values"]) == max(len(each["levels"]), 1)


async def test_limits_are_kept_until_they_are_reset(client, save, sessions):
    changed = {"removable_files": [5, 50, 500], "removable_part": [0.25]}
    assert (await save(**changed)).status_code == 200
    values = await _values(client)
    assert {name: values[name] for name in changed} == changed
    async with sessions() as session:
        limits = await load_limits(session)
        assert (limits.removable_files, limits.removable_part) == ((5, 50, 500), 0.25)
        assert isinstance(limits.removable_files[0], int)
        assert (await session.get(AppSetting, "limits")).value == changed

    # What equals its default isn't stored, so that a later default reaches it.
    await save(removable_files=[10, 100, 1000], delete_files_part=[0.3])
    async with sessions() as session:
        assert (await session.get(AppSetting, "limits")).value == {"delete_files_part": [0.3]}
    await save()
    async with sessions() as session:
        assert await session.get(AppSetting, "limits") is None
        assert await load_limits(session) == Limits()


@pytest.mark.parametrize(
    ("name", "values", "reason"),
    [
        ("something", [1], "no limit with the name"),
        ("removable_files", [1, 2], "a number is missing"),
        ("removable_files", [10, 10, 20], "higher number than the one before"),
        ("removable_files", [0, 1, 2], "whole numbers from 1"),
        ("small_file_bytes", [1.5], "whole numbers from 1"),
        ("small_file_bytes", [1e300], "whole numbers from 1"),
        ("removable_part", [0], "above 0 and at most 100"),
        ("removable_part", [1.1], "above 0 and at most 100"),
    ],
)
async def test_limits_that_make_no_sense(client, save, name, values, reason):
    before = await _values(client)
    answer = await save(**{"small_partitions_part": [0.9], name: values})
    assert answer.status_code == 422
    assert reason in answer.json()["detail"]
    assert await _values(client) == before


async def test_a_stored_limit_that_no_longer_fits_gets_its_default(sessions):
    stored = {"gone": [1], "removable_files": [3], "removable_part": [0.25]}
    async with sessions() as session:
        await session.execute(insert(AppSetting).values(name="limits", value=stored))
        limits = await load_limits(session)
    assert (limits.removable_files, limits.removable_part) == ((10, 100, 1000), 0.25)


async def _dashboard(client):
    return (await client.get("/api/dashboard")).json()


async def test_the_next_inspection_uses_the_limits(client, save, tables, inspect, table_ids):
    path = "/fixtures/iceberg/v2_equality_deletes"
    await inspect(path)
    shown = await _dashboard(client)
    assert [each["title"] for each in shown["findings"]] == ["Equality deletes"]
    assert shown["findings"][0]["table_name"] == "orders"
    assert shown["levels"] == {"low": 1, "medium": 0, "high": 0}

    await save(equality_deletes=[2, 3, 4])
    assert len((await _dashboard(client))["findings"]) == 1
    await inspect(path)
    shown = await _dashboard(client)
    assert (shown["findings"], sum(shown["levels"].values())) == ([], 0)
    assert [(each["kind"], each["title"], each["versions"]) for each in shown["changes"]] == [
        ("resolved", "Equality deletes", None),
        ("new_versions", None, 4),
        ("found", "Equality deletes", None),
    ]


async def test_tables_that_were_not_checked_are_named(client, tables, inspect, sessions, table_ids):
    first, second = table_ids
    nothing = "No inspection has looked for problems yet"
    shown = await _dashboard(client)
    assert shown["tables"] == 2
    assert [(each["table_id"], each["reason"]) for each in shown["not_checked"]] == [
        (second, nothing),
        (first, nothing),
    ]
    await inspect("/fixtures/iceberg/v2_equality_deletes")
    assert [each["table_id"] for each in (await _dashboard(client))["not_checked"]] == [second]
    # It worked before, but what is known gets out of date.
    async with sessions() as session:
        await session.execute(
            update(TrackedTable).where(TrackedTable.id == first).values(check_error="Access denied")
        )
        await session.commit()
    assert {each["reason"] for each in (await _dashboard(client))["not_checked"]} == {
        nothing,
        "It could not be opened: Access denied",
    }


async def test_the_sizes_of_the_tables_are_added_up(client, sessions, table_ids):
    shown = await _dashboard(client)
    assert (shown["bytes"], shown["sizes_unknown"]) == (0, 2)

    async def set_size(table_id, size):
        report = {"result": "readable", "format": "iceberg", "bytes": size}
        async with sessions() as session:
            await session.execute(
                update(TrackedTable).where(TrackedTable.id == table_id).values(report=report)
            )
            await session.commit()

    await set_size(table_ids[0], 3_000_000_000)
    await set_size(table_ids[1], None)
    shown = await _dashboard(client)
    assert (shown["bytes"], shown["sizes_unknown"]) == (3_000_000_000, 1)
    await set_size(table_ids[1], 5)
    shown = await _dashboard(client)
    assert (shown["bytes"], shown["sizes_unknown"]) == (3_000_000_005, 0)
    # A table says itself how large it is, and a wrong number must not hide all others.
    await set_size(table_ids[1], 10**30)
    assert (await _dashboard(client))["bytes"] == 10**30 + 3_000_000_000


async def test_the_worst_findings_come_first(client, sessions, table_ids):
    def finding(table_id, level, **others):
        return {
            "table_id": table_id,
            "table_uuid": "",
            "rule": "small_files",
            "subject": others.pop("subject", level),
            "level": level,
            "content": {"title": f"{level} {table_id}"},
            "seen": True,
            "dismissed_level": None,
            **others,
        }

    first, second = table_ids
    rows = [
        finding(first, "low"),
        finding(first, "high"),
        finding(second, "medium"),
        finding(second, "high"),
        finding(first, "high", subject="hidden", dismissed_level="high"),
        finding(first, "high", subject="gone", seen=False),
        finding(first, "high", subject="of an earlier table", table_uuid="old"),
        *[finding(second, "low", subject=f"{number}") for number in range(60)],
    ]
    async with sessions() as session:
        await session.execute(insert(Finding), rows)
        await session.commit()
    shown = await _dashboard(client)
    assert shown["levels"] == {"low": 61, "medium": 1, "high": 2}
    assert shown["by_table"] == [
        {"table_id": first, "low": 1, "medium": 0, "high": 1},
        {"table_id": second, "low": 60, "medium": 1, "high": 1},
    ]
    assert len(shown["findings"]) == 50
    assert [each["title"] for each in shown["findings"][:4]] == [
        f"high {second}",
        f"high {first}",
        f"medium {second}",
        f"low {second}",
    ]
