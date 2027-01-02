"""The rules that only fit Iceberg tables."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from tablesleuth.schemas.connections import MaintenanceStatus
from tablesleuth.schemas.tables import CatalogSource
from tablesleuth.services.findings import (
    IcebergFacts,
    Limits,
    Manifest,
    TableFacts,
    Unused,
    commands_for,
    judge,
)
from tablesleuth.services.findings.rules import RULES
from tablesleuth.services.findings.snapshots import Retention, old_snapshots
from tablesleuth.services.inspection.column_searches import ColumnSearches
from tablesleuth.services.inspection.facts import (
    Ref,
    SnapshotFacts,
    StatisticsFact,
    Totals,
    pack,
)
from tablesleuth.services.inspection.file_lists import read_list

NOW = datetime(2026, 12, 30, tzinfo=UTC)
DAY = 86_400_000
FIVE_DAYS = Retention(timedelta(days=5), 1)
SOURCE = CatalogSource(kind="catalog", catalog="lake", namespace=["sales"], table="orders")


def _snapshot(number, *, parent=None, days=0, operation="append", rows=1000, **summary):
    return SnapshotFacts(
        snapshot_id=str(number),
        parent_id=None if parent is None else str(parent),
        committed_at=NOW - timedelta(days=days),
        operation=operation,
        schema_id=0,
        totals="known",
        summary={name.replace("_", "-"): str(value) for name, value in summary.items()},
        numbers=Totals(stored_rows=rows),
    )


def _line(ages, first=0):
    """Return snapshots that follow each other. The last one has the last age."""
    return [
        _snapshot(first + place, parent=first + place - 1 if place else None, days=days)
        for place, days in enumerate(ages)
    ]


def _ref(name, snapshot, kind="branch", age=None, count=None, snapshot_age=None):
    return Ref(name, kind, str(snapshot), age, count, snapshot_age)


def _metadata(snapshots, refs=None, statistics=()):
    current = snapshots[-1].snapshot_id
    refs = [_ref("main", current)] if refs is None else refs
    return IcebergFacts(NOW, current, snapshots, refs, statistics)


def _old(metadata, retention=FIVE_DAYS):
    return {int(each.snapshot_id) for each in old_snapshots(metadata, retention)}


def test_snapshots_are_old_by_age_but_the_current_one_never():
    line = _line([9, 8, 5, 4])
    assert _old(_metadata(line)) == {0, 1}
    assert _old(_metadata(_line([99, 98]))) == {0}


def test_the_smallest_number_of_snapshots_is_kept():
    assert _old(_metadata(_line([9, 8, 7, 6])), Retention(timedelta(days=5), 3)) == {0}


def test_tags_keep_one_snapshot_and_branches_keep_theirs():
    line = _line([20, 19, 18, 17, 16, 0])
    refs = [_ref("main", 5), _ref("release", 0, "tag"), _ref("audit", 3, count=2)]
    assert _old(_metadata(line, refs)) == {1, 4}
    # A branch's own age, which is longer than the table's.
    refs[2] = _ref("audit", 3, snapshot_age=19 * DAY)
    assert _old(_metadata(line, refs)) == {4}


def test_branches_and_tags_expire_too():
    line = _line([20, 19, 0])
    refs = [_ref("main", 2), _ref("release", 0, "tag", age=10 * DAY), _ref("audit", 1, count=9)]
    assert _old(_metadata(line, refs)) == set()
    assert _old(_metadata(line, refs), Retention(timedelta(days=5), 1, timedelta(days=7))) == {0, 1}


def test_snapshots_that_were_rolled_back_go_by_age():
    lost = [_snapshot(10, parent=0, days=6), _snapshot(11, parent=0, days=1)]
    assert _old(_metadata([*lost, *_line([4, 0])])) == {10}


def test_damaged_metadata_does_not_lead_in_a_circle():
    line = [_snapshot(1, parent=2, days=9), _snapshot(2, parent=1, days=8)]
    assert _old(_metadata(line)) == {1}


def _judge(metadata, *, files=(), properties=None, **others):
    facts = TableFacts(
        format="iceberg",
        files=read_list(pack(list(files))[1]),
        partitioned=False,
        searches=ColumnSearches(0, 0, []),
        properties=properties or {},
        iceberg=metadata,
        commands=commands_for(SOURCE, "iceberg"),
        **others,
    )
    verdict = judge(facts, Limits())
    return verdict.problems, verdict.unchecked


EMPTY = IcebergFacts(NOW, None, [], [], [])


@pytest.mark.parametrize(
    ("old", "new", "level"), [(9, 0, None), (10, 0, "low"), (10, 11, None), (100, 9, "medium")]
)
def test_many_old_snapshots(old, new, level):
    problems, unchecked = _judge(_metadata(_line([30] * old + [1] * new + [0])))
    assert unchecked == {}
    assert [(name, each.level) for name, each in problems] == (
        [("old_snapshots", level)] if level else []
    )
    if level:
        [(_, problem)] = problems
        assert problem.command == "CALL lake.system.expire_snapshots(table => 'sales.orders')"
        assert [each.value for each in problem.evidence] == [
            old + new + 1,
            old,
            "30 days",
            "5 days",
        ]


def test_old_snapshots_say_what_expiring_them_frees():
    metadata = replace(_metadata(_line([30] * 20 + [0])), unused=Unused(3, 5000))
    [(_, problem)], _ = _judge(metadata)
    assert [(each.value, each.unit) for each in problem.evidence[-2:]] == [
        (3, "count"),
        (5000, "bytes"),
    ]


def test_the_table_says_how_long_snapshots_stay():
    metadata = _metadata(_line([30] * 20 + [0]))
    longer = {"history.expire.max-snapshot-age-ms": str(31 * DAY)}
    assert _judge(metadata, properties=longer) == ([], {})
    assert _judge(metadata, properties={"history.expire.min-snapshots-to-keep": "12"}) == ([], {})
    # Iceberg refuses to expire these, so there is nothing to suggest.
    assert _judge(metadata, properties={"gc.enabled": "false"}) == ([], {})
    _, unchecked = _judge(metadata, properties={"history.expire.max-snapshot-age-ms": "Hidden"})
    assert set(unchecked) == {"old_snapshots"}


LARGEST = 2**63 - 1


def test_the_largest_number_means_for_good():
    metadata = _metadata(_line([30] * 20 + [0]))
    for name in ("history.expire.max-snapshot-age-ms", "history.expire.min-snapshots-to-keep"):
        assert _judge(metadata, properties={name: str(LARGEST)}) == ([], {})
    ref_age = {"history.expire.max-ref-age-ms": str(LARGEST)}
    assert [name for name, _ in _judge(metadata, properties=ref_age)[0]] == ["old_snapshots"]
    refs = [_ref("main", 20, snapshot_age=LARGEST), _ref("release", 0, "tag", age=LARGEST)]
    assert _judge(_metadata(metadata.snapshots, refs)) == ([], {})
    aws = _aws({"maxSnapshotAgeHours": 2**31 - 1, "minSnapshotsToKeep": 1})
    assert _judge(metadata, **aws) == ([], {})


def test_a_number_that_makes_no_sense_only_stops_its_rule():
    problems, unchecked = _judge(
        _metadata(_line([0])),
        files=_equality(1),
        properties={"history.expire.max-snapshot-age-ms": "9" * 5000},
    )
    assert [name for name, _ in problems] == ["equality_deletes"]
    assert set(unchecked) == {"old_snapshots"}


def _changed(*newer, made_for="0", kind="columns"):
    """Return the finding about statistics of the first snapshot, after some changes."""
    line = [_snapshot(0)]
    for number, (operation, summary) in enumerate(newer, 1):
        line.append(_snapshot(number, parent=number - 1, operation=operation, **summary))
    problems, unchecked = _judge(_metadata(line, statistics=[StatisticsFact(kind, made_for, 1)]))
    return [(each.level, each.evidence[0].value) for _, each in problems], unchecked


def test_outdated_statistics():
    assert _changed(("append", {"added_records": 99})) == ([], {})
    assert _changed(("append", {"added_records": 100})) == ([("low", 100)], {})
    two = [("append", {"added_records": 300}), ("delete", {"added_position_deletes": 200})]
    assert _changed(*two) == ([("medium", 500)], {})
    assert _changed(*two, made_for="2") == ([], {})
    # Those about partitions are not what the rule is about.
    assert _changed(*two, kind="partitions") == ([], {})


def test_rewriting_files_does_not_outdate_statistics():
    rewritten = {"added_records": 1000, "deleted_records": 1000}
    assert _changed(("replace", rewritten)) == ([], {})
    # Only the difference is certain.
    updated = {"added_records": 1000, "deleted_records": 850}
    assert _changed(("overwrite", updated)) == ([("low", 150)], {})


def test_statistics_of_an_unknown_snapshot_are_not_judged():
    problems, unchecked = _changed(("append", {"added_records": 900}), made_for="77")
    assert problems == []
    assert set(unchecked) == {"outdated_statistics"}


def _equality(count):
    return [
        {
            "content": "equality deletes",
            "path": f"{number}",
            "partition": [],
            "rows": 2,
            "bytes": 10,
        }
        for number in range(count)
    ]


@pytest.mark.parametrize(("count", "level"), [(1, "low"), (100, "medium"), (1000, "high")])
def test_equality_deletes(count, level):
    [(name, problem)], _ = _judge(EMPTY, files=_equality(count))
    assert (name, problem.level) == ("equality_deletes", level)
    assert [each.value for each in problem.evidence] == [count, 2 * count]
    assert "'delete-file-threshold', '1'" in problem.command


def _aws(settings=None, **states):
    jobs = [
        {
            "kind": kind,
            "state": states.get(kind, "successful"),
            "failure": "Tags are not supported" if states.get(kind) == "failed" else None,
            "settings": (settings or {}) if kind == "snapshots" else {},
        }
        for kind in ("compaction", "snapshots", "files")
    ]
    return {"in_s3_tables": True, "maintenance": MaintenanceStatus.model_validate({"jobs": jobs})}


SETTINGS = {"maxSnapshotAgeHours": 120, "minSnapshotsToKeep": 1}


def test_maintenance_by_aws():
    assert _judge(EMPTY, **_aws(SETTINGS)) == ([], {})
    problems, _ = _judge(EMPTY, **_aws(SETTINGS, snapshots="failed", files="disabled"))
    assert [(name, each.subject, each.level) for name, each in problems] == [
        ("aws_maintenance", "snapshots", "medium"),
        ("aws_maintenance", "files", "low"),
    ]
    assert problems[0][1].evidence[-1].value == "Tags are not supported"


def test_aws_has_its_own_settings_for_snapshots():
    metadata = _metadata(_line([30] * 20 + [0]))
    [(_, problem)], _ = _judge(metadata, **_aws(SETTINGS))
    assert problem.command is None
    assert "AWS" in problem.advice
    assert _judge(metadata, **_aws({**SETTINGS, "maxSnapshotAgeHours": 800})) == ([], {})
    _, unchecked = _judge(metadata, **_aws())
    assert unchecked == {"old_snapshots": "AWS's settings for snapshots could not be read"}


def test_without_an_answer_from_aws_nothing_is_said_about_it():
    problems, unchecked = _judge(EMPTY, in_s3_tables=True, maintenance_error="AWS refused")
    assert problems == []
    assert unchecked == {"old_snapshots": "AWS refused", "aws_maintenance": "AWS refused"}


def test_delta_tables_are_not_asked_about_iceberg():
    verdict = judge(TableFacts(format="delta", files=None, partitioned=False), Limits())
    titles = {name for name, rule in RULES.items() if rule.format != "iceberg"}
    assert set(verdict.unchecked) == titles


def _manifests(*sizes, content="data", spec=0):
    return [Manifest(content, spec, size) for size in sizes]


@pytest.mark.parametrize(
    ("count", "level"), [(100, None), (101, "low"), (501, "medium"), (2002, "high")]
)
def test_many_manifests(count, level):
    metadata = replace(EMPTY, manifests=_manifests(*[7000] * count))
    problems, unchecked = _judge(metadata, files=_equality(1)[:0])
    assert unchecked == {}
    assert [(name, each.level) for name, each in problems] == (
        [("many_manifests", level)] if level else []
    )
    if level:
        [(_, problem)] = problems
        # All of them fit in one or two of 8 MB.
        assert [each.value for each in problem.evidence] == [count, 2 if count == 2002 else 1, 0]
        assert problem.command == "CALL lake.system.rewrite_manifests(table => 'sales.orders')"


def test_manifests_that_can_not_be_merged():
    full = 8_000_000
    assert _judge(replace(EMPTY, manifests=_manifests(*[full] * 300))) == ([], {})
    # Half of them have to go at least.
    some = _manifests(*[full] * 200, *[100] * 150)
    assert _judge(replace(EMPTY, manifests=some)) == ([], {})
    # Those for other files, or for another way of partitioning, stay apart.
    apart = [
        each
        for spec in range(60)
        for content in ("data", "deletes")
        for each in _manifests(9, 9, content=content, spec=spec)
    ]
    [(_, problem)], _ = _judge(replace(EMPTY, manifests=apart))
    assert [each.value for each in problem.evidence[:2]] == [240, 120]
    smaller = {"commit.manifest.target-size-bytes": "9"}
    assert _judge(replace(EMPTY, manifests=apart), properties=smaller) == ([], {})


def test_manifests_that_are_not_known():
    _, unchecked = _judge(replace(EMPTY, manifests="Access was denied"))
    assert unchecked == {"many_manifests": "Access was denied"}
