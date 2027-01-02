"""Each rule, just below and just above its limits."""

from datetime import UTC, datetime

import pyarrow as pa
import pytest

from tablesleuth.schemas.tables import CatalogSource, PathSource
from tablesleuth.services.findings import IcebergFacts, Limits, TableFacts, commands_for, judge
from tablesleuth.services.findings.rules import RULES
from tablesleuth.services.inspection.column_searches import ColumnSearches
from tablesleuth.services.inspection.facts import FILES, pack
from tablesleuth.services.inspection.file_lists import read_list

MB = 1_000_000
SOURCE = CatalogSource(kind="catalog", catalog="lake", namespace=["sales"], table="orders")


def _file(size, *, day=None, content="data", rows=100, spec=0):
    return {
        **dict.fromkeys(FILES.names),
        "content": content,
        "path": "x",
        "partition": [] if day is None else [("day", day)],
        "spec_id": spec,
        "rows": rows,
        "bytes": size,
    }


def _facts(files, **others):
    partitioned = any(each["partition"] for each in files)
    return TableFacts(
        format="iceberg",
        files=read_list(pack(files)[1]),
        partitioned=partitioned,
        searches=ColumnSearches(0, 0, []),
        iceberg=IcebergFacts(datetime.now(UTC), None, [], [], []),
        commands=commands_for(SOURCE, "iceberg"),
        **others,
    )


def _found(files, **others):
    verdict = judge(_facts(files, **others), Limits())
    assert verdict.unchecked == {}
    assert verdict.checked == [name for name, rule in RULES.items() if rule.format != "delta"]
    return dict(verdict.problems)


def _numbers(problem):
    return {each.label: each.value for each in problem.evidence}


def test_an_empty_table_has_no_problems():
    assert _found([]) == {}


@pytest.mark.parametrize(
    ("small", "level"), [(10, None), (11, "low"), (101, "medium"), (1001, "high")]
)
def test_small_files(small, level):
    """All of them fit into one file, so one less than their number can go."""
    found = _found([_file(1000)] * small)
    if level is None:
        assert found == {}
        return
    problem = found["small_files"]
    assert problem.level == level
    assert _numbers(problem) == {
        "Data files": small,
        "Small ones": small,
        "Files after compaction, estimated": 1,
    }
    assert problem.command == (
        "CALL lake.system.rewrite_data_files(table => 'sales.orders', "
        "options => map('min-input-files', '2'))"
    )


def test_files_that_are_large_enough_are_not_small():
    assert _found([_file(32 * MB)] * 100) == {}
    assert "small_files" in _found([_file(32 * MB - 1)] * 100)


def test_small_files_between_many_large_ones_do_not_matter():
    small = [_file(1000)] * 21
    assert _found([*small, *[_file(200 * MB)] * 20]) == {}
    assert "small_files" in _found([*small, *[_file(200 * MB)] * 19])


def test_compaction_makes_files_of_the_size_that_the_table_asks_for():
    files = [_file(30 * MB)] * 100
    [usual] = _found(files).values()
    assert _numbers(usual)["Files after compaction, estimated"] == 24
    [own] = _found(files, properties={"write.target-file-size-bytes": "1000000000"}).values()
    assert _numbers(own)["Files after compaction, estimated"] == 3
    [unclear] = _found(files, properties={"write.target-file-size-bytes": "Hidden"}).values()
    assert _numbers(unclear) == _numbers(usual)


def test_a_file_for_each_partition_is_a_problem_of_the_partitions():
    """As in a real table, where AWS reported a successful compaction that changed nothing."""
    found = _found([_file(300_000, day=f"{day}") for day in range(142)])
    assert list(found) == ["small_partitions"]
    problem = found["small_partitions"]
    assert (problem.level, problem.command) == ("medium", None)
    assert _numbers(problem) == {"Partitions": 142, "Small ones": 142, "Usual size": 300_000}


@pytest.mark.parametrize(
    ("small", "large", "found"),
    [(9, 0, False), (10, 0, True), (10, 10, True), (10, 11, False)],
)
def test_small_partitions(small, large, found):
    files = [_file(MB, day=f"{day}") for day in range(small)]
    files += [_file(100 * MB, day=f"large {day}") for day in range(large)]
    assert ("small_partitions" in _found(files)) == found


def test_a_table_without_partitions_has_none_that_are_small():
    assert _found([_file(1000)]) == {}


def test_the_same_partition_in_two_layouts_is_not_merged():
    files = [_file(1000, day="1", spec=spec) for spec in range(2) for _ in range(20)]
    problem = _found(files)["small_files"]
    assert _numbers(problem)["Files after compaction, estimated"] == 2


@pytest.mark.parametrize(
    ("largest", "usual", "level"),
    [
        (999 * MB, 40 * MB, None),
        (1000 * MB, 101 * MB, None),
        (1000 * MB, 100 * MB, "low"),
        (10_000 * MB, 100 * MB, "medium"),
    ],
)
def test_uneven_partitions(largest, usual, level):
    files = [_file(usual, day=f"{day}") for day in range(4)] + [_file(largest)]
    files[-1]["partition"] = [("day", None)]
    found = _found(files)
    if level is None:
        assert found == {}
        return
    problem = found["uneven_partitions"]
    assert problem.level == level
    assert _numbers(problem)["Largest partition"] == "day is empty"
    assert _numbers(problem)["Difference"] == largest / usual


@pytest.mark.parametrize("content", ["position deletes", "deletion vector"])
@pytest.mark.parametrize(("deleted", "level"), [(9, None), (10, "medium"), (30, "high")])
def test_deleted_rows(content, deleted, level):
    found = _found([_file(100 * MB), _file(10, content=content, rows=deleted)])
    assert (found["deleted_rows"].level if found else None) == level
    if level:
        assert _numbers(found["deleted_rows"])[
            "Deleted rows that are still stored, at most"
        ] == pytest.approx(deleted / 100)
        assert "'delete-file-threshold', '1'" in found["deleted_rows"].command


@pytest.mark.parametrize(
    ("data", "deletes", "level"),
    [(1, 9, None), (50, 10, "low"), (51, 10, None), (1000, 1000, "medium")],
)
def test_many_delete_files(data, deletes, level):
    files = [_file(100 * MB, rows=10**6)] * data
    found = _found([*files, *[_file(10, content="position deletes", rows=1)] * deletes])
    assert (found["deleted_rows"].level if found else None) == level


def test_deletion_vectors_are_not_counted_as_files():
    vectors = [_file(10, content="deletion vector", rows=1)] * 500
    assert _found([*[_file(100 * MB)] * 500, *vectors]) == {}


def test_a_rule_without_its_numbers_does_not_run():
    """The others still do."""
    files = [_file(1000)] * 20 + [_file(10, content="position deletes", rows=None)]
    verdict = judge(_facts(files), Limits())
    assert [name for name, _ in verdict.problems] == ["small_files"]
    assert verdict.unchecked == {
        "deleted_rows": "The table doesn't say how many rows its files have"
    }

    nothing = judge(TableFacts(format="delta", files=None, partitioned=True), Limits())
    assert (nothing.problems, nothing.checked) == ([], [])
    assert set(nothing.unchecked) == {
        name for name, rule in RULES.items() if rule.format != "iceberg"
    }


def test_nobody_has_to_compact_in_s3_tables():
    files = [_file(1000)] * 20 + [_file(10, content="position deletes", rows=1000)]
    facts = _facts(files, in_s3_tables=True)
    problems = [each for _, each in judge(facts, Limits()).problems]
    assert len(problems) == 2
    for problem in problems:
        assert problem.command is None
        assert "AWS" in problem.advice


def test_commands_quote_names():
    strange = CatalogSource(kind="catalog", catalog="my-lake", namespace=["a.b"], table="it's `x`")
    command = commands_for(strange, "iceberg").compact
    assert command == (
        r"CALL `my-lake`.system.rewrite_data_files(table => '`a.b`.`it\'s ``x```', "
        "options => map('min-input-files', '2'))"
    )
    path = PathSource(kind="path", path="s3://lake/a`; DROP TABLE x")
    assert commands_for(path, "delta").compact == "OPTIMIZE delta.`s3://lake/a``; DROP TABLE x`"
    # Spark's own catalog has the Delta tables, whatever the user calls the connection to it.
    assert commands_for(strange, "delta").vacuum == "VACUUM `a.b`.`it's ``x```"
    assert commands_for(strange, "delta").expire is None


def test_no_commands_for_a_name_that_hides_something():
    for name in ("a\nb", "a\u202eb"):
        source = CatalogSource(kind="catalog", catalog="lake", namespace=["x"], table=name)
        assert commands_for(source, "iceberg") == commands_for(
            PathSource(kind="path", path="/tables/iceberg"), "iceberg"
        )


def test_the_order_of_the_files_does_not_matter():
    files = [_file(size * MB, day=f"{size % 3}") for size in range(1, 60)]
    assert _found(files) == _found(files[::-1])
    assert isinstance(_facts(files).files, pa.Table)


def test_commands_that_are_not_part_of_a_finding():
    commands = commands_for(SOURCE, "iceberg")
    # Copying the first one may not delete anything.
    assert commands.unused_files == (
        "CALL lake.system.remove_orphan_files(table => 'sales.orders', dry_run => true)"
    )
    assert commands.version_3 == (
        "ALTER TABLE lake.sales.orders SET TBLPROPERTIES ('format-version' = '3')"
    )
