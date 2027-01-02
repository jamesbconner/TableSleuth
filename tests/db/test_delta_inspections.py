"""Inspects the Delta test tables, and compares what is kept with Spark's answers."""

import json
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import select

from tablesleuth.db import SchemaVersion, TaskStatus
from tablesleuth.services import inspection, tasks
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.inspection import delta, steps
from tablesleuth.workers import harness
from tablesleuth.workers.inspection import _read_older

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"
EXPECTED = {
    name: answer
    for file in TABLES.glob("expected-delta*.json")
    for name, answer in json.loads(file.read_text(encoding="utf-8")).items()
}


def _log(tables, name, version, kind="json"):
    return tables / "delta" / name / "_delta_log" / f"{version:020}.{kind}"


@pytest.fixture
def versions(client, table_ids):
    """Return the stored versions by number."""

    async def use():
        page = (await client.get(f"/api/tables/{table_ids[0]}/snapshots")).json()
        return {int(each["snapshot_id"]): each for each in page["snapshots"]}

    return use


@pytest.fixture
def older(sessions, table_ids):
    """Read older versions of the table "orders" as a worker does."""

    async def use():
        async with sessions() as session:
            task_id = (await inspection.start(session, table_ids[0], inspection.READ_OLDER)).id
        await harness._run(task_id, _read_older)
        async with sessions() as session:
            return await tasks.get_task(session, task_id)

    return use


@pytest.mark.parametrize("name", sorted(EXPECTED))
async def test_versions_and_files_match_spark(tables, inspect, versions, files, name):
    answer = EXPECTED[name]
    task = await inspect(f"/fixtures/{name}")
    assert task.status is TaskStatus.COMPLETED
    assert task.result_summary["result"] == "complete"

    found = await versions()
    commits = {
        int(file.stem)
        for file in (tables / name / "_delta_log").glob("0*.json")
        if file.stem.isdecimal()
    }
    assert set(found) == commits
    for version, spark in answer["versions"].items():
        assert found[int(version)]["rows"] == spark["rows"]
    current = found[max(found)]
    assert [number for number, each in found.items() if each["is_current"]] == [max(found)]
    assert (current["data_files"], current["rows"]) == (answer["live_files"], answer["rows"])
    assert {each["totals"] for each in found.values()} == {"known"}

    count, listed = await files()
    contents = Counter(file["content"] for file in listed)
    assert (contents["data"], contents["deletion vector"]) == (
        current["data_files"],
        current["delete_files"],
    )
    assert sum(file["bytes"] for file in listed) == current["bytes"]
    on_disk = {file["path"] for file in listed}
    assert count == len(on_disk)
    assert all((tables / name / path).is_file() for path in on_disk if "%" not in path)


async def test_partitions_have_their_current_names(tables, inspect, files):
    await inspect("/fixtures/delta/partitioned")
    _, listed = await files()
    rows = Counter()
    for file in listed:
        sign = 1 if file["content"] == "data" else -1
        rows[tuple(file["partition"])] += sign * file["rows"]
    assert rows == {
        (("area", each["area"]), ("day", each["day"])): each["rows"]
        for each in EXPECTED["delta/partitioned"]["partitions"]
    }


async def test_schemas_are_numbered_and_not_repeated(sessions, tables, inspect, versions):
    await inspect("/fixtures/delta/column_mapping")
    async with sessions() as session:
        stored = await session.scalars(select(SchemaVersion).order_by(SchemaVersion.schema_id))
        names = [[field["name"] for field in each.fields] for each in stored]
    assert names == [["id", "category", "amount"], ["id", "kind", "amount"], ["id", "kind"]]
    found = await versions()
    assert [found[number]["schema_id"] for number in sorted(found)] == [0, 0, 1, 2, 2]


async def test_versions_without_the_start_of_the_log_are_not_counted(tables, inspect, versions):
    # delta-rs opens version 3 to 5 without this checkpoint, and finds a third of the files.
    for file in _log(tables, "cleaned_log", 3).parent.glob("*3.checkpoint*"):
        file.unlink()
    task = await inspect("/fixtures/delta/cleaned_log")
    assert task.result_summary["result"] == "complete"
    found = await versions()
    assert [found[number]["totals"] for number in range(3, 9)] == ["unavailable"] * 3 + [
        "known"
    ] * 3
    assert [found[number]["data_files"] for number in range(3, 9)] == [None] * 3 + [12, 14, 16]
    assert found[3]["operation"] == "WRITE"


async def test_a_table_whose_log_has_no_start_is_not_read(client, tables, table_ids, inspect):
    _log(tables, "clustering", 0).unlink()
    task = await inspect("/fixtures/delta/clustering")
    assert task.result_summary["result"] == "unreadable"
    [past] = (await client.get(f"/api/tables/{table_ids[0]}/inspections")).json()
    assert past["missing"][0].startswith("The start of its log is gone")


async def test_a_commit_that_says_nothing_does_not_shift_the_others(tables, inspect, versions):
    file = _log(tables, "clustering", 2)
    lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
    file.write_text("".join(line for line in lines if "commitInfo" not in line), encoding="utf-8")
    await inspect("/fixtures/delta/clustering")
    found = await versions()
    assert [found[number]["operation"] for number in range(5)] == [
        "CREATE TABLE",
        "WRITE",
        None,
        "WRITE",
        "OPTIMIZE",
    ]
    assert found[2]["data_files"] == 4


async def test_only_new_versions_are_read(tables, inspect, versions, monkeypatch):
    read, original = [], delta.VersionReader.read

    def count(self, version):
        read.append(version)
        return original(self, version)

    monkeypatch.setattr(delta.VersionReader, "read", count)
    hidden = [
        (file, file.with_suffix(file.suffix + ".hidden"))
        for version in (3, 4)
        for file in (_log(tables, "clustering", version, kind) for kind in ("json", "crc"))
    ]
    for file, away in hidden:
        file.rename(away)
    first = await inspect("/fixtures/delta/clustering")
    assert (first.result_summary["new_snapshots"], read) == (3, [0, 1, 2])
    read.clear()
    assert (await inspect("/fixtures/delta/clustering")).result_summary["new_snapshots"] == 0
    assert read == []
    for file, away in hidden:
        away.rename(file)
    assert (await inspect("/fixtures/delta/clustering")).result_summary["new_snapshots"] == 2
    assert read == [3, 4]
    found = await versions()
    assert [found[number]["is_current"] for number in range(5)] == [False] * 4 + [True]


async def test_older_versions_are_read_on_request(
    client, table_ids, tables, inspect, older, versions, monkeypatch
):
    monkeypatch.setattr(steps, "VERSIONS_AT_ONCE", 2)
    await inspect("/fixtures/delta/v2_checkpoints")

    async def state():
        found = await versions()
        return "".join("x" if found[n]["totals"] == "known" else "-" for n in range(6))

    assert await state() == "----xx"
    page = (await client.get(f"/api/tables/{table_ids[0]}/snapshots?limit=1")).json()
    assert (page["total"], page["unread"], len(page["snapshots"])) == (6, 4, 1)
    # Inspecting again doesn't go further back.
    await inspect("/fixtures/delta/v2_checkpoints")
    assert await state() == "----xx"
    assert (await older()).result_summary == {"versions": 2}
    assert await state() == "--xxxx"
    await older()
    assert await state() == "xxxxxx"
    assert (await older()).result_summary == {"versions": 0}


async def test_versions_that_the_log_dropped_can_no_longer_be_read(
    tables, inspect, older, versions, monkeypatch
):
    monkeypatch.setattr(steps, "VERSIONS_AT_ONCE", 1)
    await inspect("/fixtures/delta/cleaned_log")
    for version in (3, 4, 5):
        for file in _log(tables, "cleaned_log", version).parent.glob(f"{version:020}.*"):
            file.unlink()
    assert (await older()).result_summary == {"versions": 1}
    await inspect("/fixtures/delta/cleaned_log")
    found = await versions()
    assert [found[number]["totals"] for number in range(3, 9)] == ["unavailable"] * 3 + [
        "not_read",
        "known",
        "known",
    ]
    assert [found[number]["in_table"] for number in range(3, 9)] == [False] * 3 + [True] * 3


async def test_a_failure_halfway_keeps_what_was_read(tables, inspect, versions, monkeypatch):
    original = delta.VersionReader.read

    def fail(self, version):
        if version == 3:
            raise ConnectionFailedError("Not reachable")
        return original(self, version)

    with monkeypatch.context() as patch:
        patch.setattr(delta.VersionReader, "read", fail)
        task = await inspect("/fixtures/delta/clustering")
    assert task.result_summary["result"] == "partial"
    assert "The totals of some versions: Not reachable" in str(task.event_log)
    found = await versions()
    assert [found[number]["totals"] for number in range(5)] == ["known"] * 3 + ["not_read"] * 2
    assert (await inspect("/fixtures/delta/clustering")).result_summary["result"] == "complete"
    assert {each["totals"] for each in (await versions()).values()} == {"known"}


async def test_iceberg_tables_have_no_older_versions(tables, inspect, older):
    await inspect("/fixtures/iceberg/v2_evolved")
    task = await older()
    assert task.status is TaskStatus.FAILED
    assert task.progress_message.startswith("Only Delta tables")


async def test_asking_for_older_versions(client, queue, table_ids):
    response = await client.post(f"/api/tables/{table_ids[0]}/older-versions")
    assert (response.status_code, response.json()["task_type"]) == (202, "read_older_versions")
    assert queue == [("tablesleuth.read_older_versions", [response.json()["id"]])]
    assert (await client.post("/api/tables/0/older-versions")).status_code == 404


@pytest.mark.parametrize(
    ("vector", "path"),
    [
        # The first is the example in Delta's protocol.
        ({"storageType": "u", "pathOrInlineDv": "ab^-aqEH.-t@S}K{vb[*k^"},
         "ab/deletion_vector_d2c639aa-8816-431a-aaf6-d3fe2512ff61.bin"),
        ({"storageType": "p", "pathOrInlineDv": "s3://lake/a.bin"}, "s3://lake/a.bin"),
        ({"storageType": "i", "pathOrInlineDv": "wi5b=000010000siXQKl0rr91000f55c8Xg0"}, None),
    ],
)  # fmt: skip
def test_the_file_of_a_deletion_vector(vector, path):
    assert delta.vector_path(vector) == path


async def test_what_spark_recorded_about_a_delete(client, table_ids, tables, inspect):
    await inspect("/fixtures/delta/deletion_vectors")
    found = (await client.get(f"/api/tables/{table_ids[0]}/snapshots/current")).json()
    assert found["snapshot"]["deleted_rows"] == 20
    assert found["written_by"] == "Apache-Spark/4.1.4 Delta-Lake/4.5.0"
    assert found["recorded"]["numDeletedRows"] == "20"
    # Its condition can hold data, so it is not kept.
    assert "predicate" not in str(found)
