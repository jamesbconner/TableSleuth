"""What the log of tables from Spark tells about their maintenance."""

import json
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tablesleuth.services.findings import DeltaFacts, Limits, TableFacts, Unused, judge
from tablesleuth.services.inspection.delta import read_version
from tablesleuth.services.inspection.delta_upkeep import OldFiles, find_old_files, read_layout
from tablesleuth.services.storage import LocationRules, iceberg_io
from tablesleuth.services.tables import (
    commits_since_checkpoint,
    read_clustering,
)
from tablesleuth.services.tables import open as open_module

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables" / "delta"
NONE = OldFiles(Unused(0, 0), Unused(0, 0))
SMALL = replace(Limits(), ordered_bytes=0, ordered_files=2)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Copy a table, and return its folder."""
    rules = LocationRules.parse(f"/fixtures={tmp_path}")
    for module in (iceberg_io, open_module):
        monkeypatch.setattr(module, "rules", lambda: rules)

    def use(name, newest=None):
        shutil.copytree(TABLES / name, tmp_path / name)
        for file in list((tmp_path / name / "_delta_log").glob("*.*")):
            if newest is not None and int(file.name[:20]) > newest:
                file.unlink()
        return tmp_path / name

    return use


def _open(folder):
    return open_module.open_delta(f"/fixtures/{folder.name}")


def _versions(delta):
    return [read_version(delta, version) for version in delta.log.commits]


def _worn_off(delta):
    layout = read_layout(delta, _versions(delta))
    facts = TableFacts("delta", None, False, delta=DeltaFacts(1, Unused(0, 0), layout, []))
    return dict(judge(facts, SMALL).problems).get("worn_off_order")


@pytest.mark.parametrize(
    ("name", "columns"), [("z_ordered", ["id", "other"]), ("clustered", ["id"])]
)
def test_order_wears_off_and_returns(folder, name, columns):
    """Spark put the files in order, wrote as much again, and put them in order once more."""
    table = folder(name, newest=5)
    delta = _open(table)
    layout = read_layout(delta, _versions(delta))
    assert (layout.columns, layout.clustered) == (columns, name == "clustered")
    assert _worn_off(delta) is not None

    for file in (TABLES / name / "_delta_log").glob("*6.json"):
        shutil.copy(file, table / "_delta_log")
    assert _worn_off(_open(table)) is None


def test_tables_without_order(folder):
    delta = _open(folder("deletion_vectors"))
    assert read_layout(delta, _versions(delta)) is None


def test_order_by_a_renamed_column(folder):
    delta = _open(folder("column_mapping"))
    changes = [SimpleNamespace(snapshot_id="4", summary={"zOrderBy": ["kind"]})]
    layout = read_layout(delta, changes)
    assert layout.columns == ["kind"]
    assert all(None not in each for each in layout.ranges["kind"])


def test_only_files_that_are_there_are_unused(folder):
    """delta-rs still names them after Spark's VACUUM has deleted them."""
    table = folder("clustered")
    delta = _open(table)
    named = delta.table.vacuum(dry_run=True)
    assert len(named) >= 10
    assert find_old_files(delta) == NONE
    for name in named[:3]:
        (table / name).write_bytes(b"12345")
    (table / "other.parquet").write_bytes(b"1")
    before = sorted(table.rglob("*"))
    assert find_old_files(delta) == OldFiles(Unused(3, 15), Unused(3, 15))
    assert sorted(table.rglob("*")) == before


def test_unused_files_in_partitions_with_odd_names(folder):
    """The log encodes the names of files once more."""
    table = folder("clustered")
    delta = _open(table)
    (table / "area=a%20b").mkdir()
    (table / "area=a%20b" / "part.parquet").write_bytes(b"123")
    named = SimpleNamespace(vacuum=lambda **_: ["area=a%2520b/part.parquet"])
    found = find_old_files(replace(delta, table=named))
    assert found == OldFiles(Unused(1, 3), Unused(1, 3))


@pytest.mark.parametrize("name", ["clustering", "row_tracking", "compacted", "deletion_vectors"])
def test_files_that_old_versions_still_need(folder, name):
    """The log names them, and they are too young for VACUUM."""
    table = folder(name)
    delta = _open(table)
    live = set(pa.table(delta.table.get_add_actions())["path"].to_pylist())
    there = {file.name: file.stat().st_size for file in table.glob("*.parquet")}
    old = [size for path, size in there.items() if path not in live]
    assert bool(old) == (name != "deletion_vectors")
    before = sorted(table.rglob("*"))
    assert find_old_files(delta) == OldFiles(Unused(len(old), sum(old)), Unused(0, 0))
    assert sorted(table.rglob("*")) == before


def test_commits_since_the_last_checkpoint(folder):
    assert commits_since_checkpoint(_open(folder("cleaned_log")).log) == [8, 7]
    assert commits_since_checkpoint(_open(folder("clustered")).log) == list(range(8, -1, -1))


def _checkpoint(table, version, domains):
    """Replace the log up to a version with the part of a checkpoint that is read here."""
    log = table / "_delta_log"
    kind = pa.struct(
        [("domain", pa.string()), ("configuration", pa.string()), ("removed", pa.bool_())]
    )
    rows = pa.table({"domainMetadata": pa.array([None, *domains], kind)})
    path = log / f"{version:020}.checkpoint.parquet"
    pq.write_table(rows, path)
    return str(path)


def test_clustering_is_also_read_from_checkpoints(folder):
    table = folder("clustered")
    log = _open(table).log
    assert read_clustering(log) == [["id"]]

    text = json.dumps({"clusteringColumns": [["address", "city"], ["day"]]})
    domain = {"domain": "delta.clustering", "configuration": text, "removed": False}
    path = _checkpoint(table, 8, [domain])
    after = replace(log, checkpoint=(path,), checkpoint_version=8)
    assert read_clustering(after) == [["address", "city"], ["day"]]
    # The newer commit wins.
    line = json.dumps({"domainMetadata": {**domain, "removed": True}})
    commit = table / "_delta_log" / f"{9:020}.json"
    commit.write_text(line, encoding="utf-8")
    newer = replace(log.commits[8], path=str(commit))
    with_commit = replace(after, commits={**log.commits, 9: newer})
    assert read_clustering(with_commit) == []

    json_checkpoint = table / "_delta_log" / "x.json"
    json_checkpoint.write_text(json.dumps({"domainMetadata": domain}), encoding="utf-8")
    v2 = replace(after, checkpoint=(str(json_checkpoint),))
    assert read_clustering(v2) == [["address", "city"], ["day"]]
