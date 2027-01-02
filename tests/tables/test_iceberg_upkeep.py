"""Checks which files only old snapshots use, against what Spark deleted when it expired them."""

from dataclasses import replace
from pathlib import Path

import pytest

from tablesleuth.services.findings import IcebergFacts, TableFacts, Unused, find_expired
from tablesleuth.services.inspection import iceberg, iceberg_upkeep
from tablesleuth.services.inspection.iceberg_upkeep import OldFileSearch
from tablesleuth.services.storage import LocationRules, iceberg_io
from tablesleuth.services.tables import open as open_module

TABLES = Path(__file__).parents[1] / "fixtures" / "tables"
# CALL ice.system.expire_snapshots(table => '…', older_than => current_timestamp())
SPARK_DELETED = {
    "v1_copy_on_write": Unused(1, 2_397),
    "v2_branches": Unused(0, 0),
    "v2_compacted": Unused(48, 70_013),
    "v2_evolved": Unused(0, 0),
    "v2_position_deletes": Unused(4, 6_104),
    "v3_deletion_vectors": Unused(1, 1_442),
    "v3_upgraded": Unused(1, 1_506),
}


@pytest.fixture
def table(monkeypatch):
    found = LocationRules.parse(f"/fixtures={TABLES}")
    for module in (iceberg_io, open_module):
        monkeypatch.setattr(module, "rules", lambda: found)
    return lambda name: open_module.open_iceberg(f"/fixtures/iceberg/{name}")


def _facts(table, **properties):
    """Return the facts as of when the table was last written, so that its tags don't expire."""
    history, details = iceberg.read_history(table), iceberg.read_details(table)
    newest = max(each.committed_at for each in history.snapshots)
    own = IcebergFacts(newest, history.current, history.snapshots, details.refs, [])
    names = {name.replace("_", "."): value for name, value in properties.items()}
    return TableFacts("iceberg", None, partitioned=False, properties=names, iceberg=own)


def _search(table, expired):
    search = OldFileSearch(table, str(table.current_snapshot().snapshot_id), expired)
    for snapshot in search.snapshots:
        search.list(snapshot)
    for manifest in list(search.manifests.values()):
        search.read(manifest)
    return search


@pytest.mark.parametrize("name", SPARK_DELETED)
def test_it_is_what_spark_deletes(table, name):
    opened = table(name)
    facts = _facts(opened)
    now = replace(facts, properties={"history.expire.max-snapshot-age-ms": "0"})
    expired, problem = find_expired(now)
    search = _search(opened, {each.snapshot_id for each in expired})
    assert problem is None
    assert search.expired() == SPARK_DELETED[name]


def test_old_files_can_be_kept(table):
    opened = table("v2_compacted")
    # None of these snapshots has the age that the table wants them to reach.
    expired, _ = find_expired(_facts(opened))
    search = _search(opened, expired)
    assert (search.old(), search.expired()) == (SPARK_DELETED["v2_compacted"], Unused(0, 0))


def test_why_it_is_not_known_what_expires(table):
    facts = _facts(table("v2_compacted"))
    wrong = replace(facts, properties={"history.expire.max-snapshot-age-ms": "soon"})
    found, problem = find_expired(wrong)
    assert found is None
    assert "history.expire.max-snapshot-age-ms is not a number" in problem
    # Iceberg refuses to expire anything then.
    assert find_expired(replace(facts, properties={"gc.enabled": "false"})) == ([], None)


def test_each_manifest_is_read_once_and_only_so_many(table, monkeypatch):
    read = []
    original = iceberg_upkeep.live_files

    def count(table, manifest):
        read.append(manifest.manifest_path)
        return original(table, manifest)

    monkeypatch.setattr(iceberg_upkeep, "live_files", count)
    opened = table("v2_maintained")
    assert _search(opened, []).too_many() is None
    assert len(read) == len(set(read)) == 27

    monkeypatch.setattr(iceberg_upkeep, "MOST_FILES", 5)
    read.clear()
    assert _search(opened, []).too_many() == "files"
    assert len(read) < 10
    monkeypatch.setattr(iceberg_upkeep, "MOST_READS", 20)
    read.clear()
    assert _search(opened, []).too_many() == "manifests"
    assert read == []
    monkeypatch.setattr(iceberg_upkeep, "MOST_READS", 4)
    assert _search(opened, []).too_many() == "snapshots"
