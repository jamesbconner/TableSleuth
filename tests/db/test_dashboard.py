"""The limits and the dashboard, through the API."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, update

from tablesleuth.db import AppSetting, Finding, Inspection, TrackedTable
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


async def _changes(client, **query):
    answer = (await client.get("/api/changes", params=query)).json()
    assert len(answer["changes"]) == min(answer["total"], query.get("limit", 10))
    return answer["changes"]


async def test_the_next_inspection_uses_the_limits(client, save, tables, inspect, table_ids):
    path = "/fixtures/iceberg/v2_equality_deletes"
    await inspect(path)
    shown = await _dashboard(client)
    assert [each["table_name"] for each in shown["by_table"]] == ["orders"]
    assert shown["levels"] == {"low": 1, "medium": 0, "high": 0}

    await save(equality_deletes=[2, 3, 4])
    assert len((await _dashboard(client))["by_table"]) == 1
    await inspect(path)
    shown = await _dashboard(client)
    assert (shown["by_table"], sum(shown["levels"].values())) == ([], 0)
    assert [(each["kind"], each["title"], each["versions"]) for each in await _changes(client)] == [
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


async def test_what_was_noticed_lately_is_counted(client, tables, inspect, sessions, table_ids):
    path = "/fixtures/iceberg/v2_equality_deletes"
    await inspect(path)
    # It has nothing new, so it doesn't count.
    await inspect(path)
    shown = await _dashboard(client)
    assert shown["recent"] == {"found": 1, "resolved": 0, "new_versions": 1}

    now = datetime.now(UTC)
    async with sessions() as session:
        await session.execute(
            update(Finding).values(first_seen_at=now - timedelta(days=8), resolved_at=now)
        )
        await session.execute(update(Inspection).values(finished_at=now - timedelta(days=8)))
        await session.commit()
    shown = await _dashboard(client)
    assert shown["recent"] == {"found": 0, "resolved": 1, "new_versions": 0}
    # The list has the same ones.
    assert [each["kind"] for each in await _changes(client)] == ["resolved"]


async def test_tables_with_the_worst_findings_come_first(client, sessions, table_ids):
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
        {"table_id": second, "table_name": "items", "low": 60, "medium": 1, "high": 1},
        {"table_id": first, "table_name": "orders", "low": 1, "medium": 0, "high": 1},
    ]


async def test_changes_can_be_filtered_by_table(client, sessions, table_ids):
    first, second = table_ids
    now = datetime.now(UTC)

    def finding(table_id, number, **others):
        times = {"first_seen_at": now - timedelta(minutes=number), "resolved_at": None}
        return {
            "table_id": table_id,
            "table_uuid": "",
            "rule": "small_files",
            "subject": f"{number}",
            "level": "low",
            "content": {"title": f"{number}"},
            "seen": True,
            **times,
            **others,
        }

    async with sessions() as session:
        rows = [
            *[finding(first, number) for number in range(1, 31)],
            finding(second, 40, resolved_at=now),
        ]
        await session.execute(insert(Finding), rows)
        await session.execute(
            update(TrackedTable).where(TrackedTable.id == second).values(name="100%_Items")
        )
        await session.commit()

    newest = await _changes(client)
    assert [(each["kind"], each["title"]) for each in newest[:3]] == [
        ("resolved", "40"),
        ("found", "1"),
        ("found", "2"),
    ]
    assert len(await _changes(client, limit=100)) == 32
    assert len(await _changes(client, limit=25, search="ORDER")) == 25
    found = await _changes(client, search="%_item")
    assert [(each["kind"], each["table_name"]) for each in found] == [
        ("resolved", "100%_Items"),
        ("found", "100%_Items"),
    ]
    # These are characters of a name, not wildcards.
    assert await _changes(client, search="o%s") == []
    assert (await client.get("/api/changes", params={"limit": 101})).status_code == 422
