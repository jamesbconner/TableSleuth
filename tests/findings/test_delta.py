"""The rules that only fit Delta tables."""

from types import SimpleNamespace

import pytest

from tablesleuth.schemas.tables import PathSource
from tablesleuth.services.findings import (
    DeltaFacts,
    Layout,
    Limits,
    TableFacts,
    Unused,
    commands_for,
    judge,
)
from tablesleuth.services.inspection.column_searches import ColumnSearches
from tablesleuth.services.inspection.facts import pack
from tablesleuth.services.inspection.file_lists import read_list

MB = 1_000_000
SOURCE = PathSource(kind="path", path="s3://lake/orders")


def _judge(*, live=100 * MB, properties=None, limits=None, **known):
    file = {"content": "data", "path": "x", "partition": [], "rows": 1, "bytes": live}
    own = {"commits_since_checkpoint": 1, "unused": Unused(0, 0), "layout": None, "changes": []}
    facts = TableFacts(
        format="delta",
        files=read_list(pack([file])[1]),
        partitioned=False,
        searches=ColumnSearches(0, 0, []),
        properties=properties or {},
        delta=DeltaFacts(**(own | known)),
        commands=commands_for(SOURCE, "delta"),
    )
    verdict = judge(facts, limits or Limits())
    return dict(verdict.problems), verdict.unchecked


def _values(problem):
    return [each.value for each in problem.evidence]


@pytest.mark.parametrize(
    ("files", "size", "level"),
    [(9, 900, None), (10, 17, None), (10, 18, "low"), (10, 43, "medium"), (10, 234, "high")],
)
def test_unused_files(files, size, level):
    """The size is in MB, next to 100 MB that are in use."""
    problems, unchecked = _judge(unused=Unused(files, size * MB))
    assert unchecked == {}
    assert {name: each.level for name, each in problems.items()} == (
        {"unused_files": level} if level else {}
    )
    if level:
        assert _values(problems["unused_files"]) == [files, size * MB, 100 * MB]
        assert problems["unused_files"].command == "VACUUM delta.`s3://lake/orders`"


def test_what_could_not_be_read_is_not_judged():
    problems, unchecked = _judge(unused="Storage did not answer", layout="Access was denied")
    assert problems == {}
    assert unchecked == {
        "unused_files": "Storage did not answer",
        "worn_off_order": "Access was denied",
    }


@pytest.mark.parametrize(
    ("commits", "interval", "level"),
    [
        (19, None, None),
        (20, None, "low"),
        (100, None, "medium"),
        (500, None, "high"),
        (19, "5", None),
        (150, "100", None),
        (200, "100", "low"),
    ],
)
def test_a_long_log(commits, interval, level):
    properties = {"delta.checkpointInterval": interval} if interval else {}
    problems, _ = _judge(commits_since_checkpoint=commits, properties=properties)
    assert {name: each.level for name, each in problems.items()} == (
        {"long_log": level} if level else {}
    )


def test_an_interval_that_makes_no_sense():
    for interval in ("0", "Hidden", "9" * 5000):
        _, unchecked = _judge(properties={"delta.checkpointInterval": interval})
        assert set(unchecked) == {"long_log"}


def _layout(*ranges, size=100 * MB, partitions=None, clustered=False):
    return Layout(
        clustered=clustered,
        columns=["id"],
        partitions=partitions or [""] * len(ranges),
        bytes=[size] * len(ranges),
        ranges={"id": list(ranges)},
    )


def _tidy(count, first=0):
    return [(10 * place, 10 * place + 9) for place in range(first, first + count)]


def test_order_that_later_files_mix_up():
    assert _judge(layout=_layout(*_tidy(20))) == ({}, {})
    # Each covers nearly everything, so a filter reads all of them and one tidy file.
    wide = [(place, 199 - place) for place in range(20)]
    problems, _ = _judge(layout=_layout(*_tidy(20), *wide[:4]))
    assert problems == {}
    [problem] = _judge(layout=_layout(*_tidy(20), *wide))[0].values()
    assert problem.level == "low"
    assert _values(problem) == [pytest.approx(0.5, abs=0.03)]
    assert problem.command == "OPTIMIZE delta.`s3://lake/orders` ZORDER BY (id)"
    [problem] = _judge(layout=_layout(*wide, clustered=True))[0].values()
    assert (problem.level, _values(problem)) == ("medium", [1.0])
    assert problem.command == "OPTIMIZE delta.`s3://lake/orders`"


def test_order_counts_by_size():
    """One large file without order matters more than many small tidy ones."""
    layout = _layout(*_tidy(100), *[(0, 999)] * 2, size=10 * MB)
    layout.bytes[-2:] = [1000 * MB] * 2
    [problem] = _judge(layout=layout)[0].values()
    assert problem.level == "medium"


def test_one_column_in_order_is_enough():
    """Right after OPTIMIZE, Spark leaves a Z-order column with few values spread out."""
    layout = _layout(*_tidy(20))
    layout.ranges["other"] = [(place, 199 - place) for place in range(20)]
    assert _judge(layout=layout) == ({}, {})


def test_order_works_for_text_and_dates():
    words = [f"{place:03}" for place in range(200)]
    tidy = [(words[place], words[place + 9]) for place in range(0, 200, 10)]
    assert _judge(layout=_layout(*tidy)) == ({}, {})
    assert set(_judge(layout=_layout(*[(each, "999") for each in words[:20]]))[0])


def test_order_only_counts_within_a_partition():
    days = [f"{day}" for day in range(2) for _ in range(20)]
    assert _judge(layout=_layout(*_tidy(20), *_tidy(20), partitions=days)) == ({}, {})


def test_order_that_can_not_be_better():
    # Two values can't be spread over more files, and small tables are read quickly anyway.
    assert _judge(layout=_layout(*[(False, True)] * 20)) == ({}, {})
    mixed = [(place, 199 - place) for place in range(20)]
    assert _judge(layout=_layout(*mixed, size=MB)) == ({}, {})
    assert _judge(layout=_layout(*mixed[:9], size=1000 * MB)) == ({}, {})


def test_order_without_limits_in_the_files():
    _, unchecked = _judge(layout=_layout(*_tidy(19), (None, None)))
    assert unchecked == {"worn_off_order": "Some files have no smallest and largest value of id"}


def _change(operation, **metrics):
    return SimpleNamespace(operation=operation, summary={"operationMetrics": metrics})


@pytest.mark.parametrize(
    "change",
    [
        # As Spark and as delta-rs write them.
        _change("UPDATE", numCopiedRows="2000000", numUpdatedRows="100000"),
        _change("DELETE", num_copied_rows=2_000_000, num_deleted_rows=100_000),
        _change(
            "MERGE",
            numTargetRowsCopied="2000000",
            numTargetRowsUpdated="40000",
            numTargetRowsDeleted="60000",
            numTargetRowsInserted="999",
        ),
    ],
)
def test_costly_changes(change):
    others = [_change("WRITE", numCopiedRows="9"), SimpleNamespace(operation="DELETE", summary={})]
    [problem] = _judge(changes=[change, *others])[0].values()
    assert problem.level == "medium"
    assert _values(problem) == [1, 100_000, 2_000_000, 20.0]
    assert "enableDeletionVectors" in problem.command
    # Turning them on is the fix, so it also ends the finding.
    on = {"delta.enableDeletionVectors": "true"}
    assert _judge(changes=[change], properties=on) == ({}, {})


def test_changes_that_are_not_costly():
    cheap = _change("UPDATE", numCopiedRows="9999999", numUpdatedRows="1000000")
    small = _change("UPDATE", numCopiedRows="999999", numUpdatedRows="1")
    nothing = _change("DELETE", numCopiedRows="0", numDeletedRows="0")
    for change in (cheap, small, nothing):
        assert _judge(changes=[change]) == ({}, {})
