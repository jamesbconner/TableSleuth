"""Compares the rows of small Parquet files. ``tests/db`` does it with whole tables."""

import shutil

import pytest

from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import duck
from tablesleuth.services.row_changes import compare as compare_module
from tablesleuth.services.row_changes.compare import Side, compare
from tablesleuth.services.storage import LocationRules


@pytest.fixture
def find(tmp_path):
    """Write the rows of two queries into files, and compare them."""

    def write(name, query):
        folder = tmp_path / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        paths = []
        for number, part in enumerate([query] if isinstance(query, str) else query):
            path = f"{folder.as_posix()}/{number}.parquet"
            with duck._connect() as connection:
                connection.execute(f"COPY ({part}) TO '{path}'")
            paths.append(path)
        pattern = f"{folder.as_posix()}/*.parquet"
        return duck.Scan("read_parquet(?)", [pattern], pattern), paths

    async def use(before, after, *key, names=lambda paths: None):
        sides = []
        for name, query in (("before", before), ("after", after)):
            scan, paths = write(name, query)
            sides.append(Side(scan, names(paths)))
        rules = LocationRules.parse(f"/here={tmp_path}")
        steps = []
        found = await duck.run(
            duck.open_for(sides[0].scan, rules),
            lambda opened: compare(opened, *sides, key, lambda *step: steps.append(step)),
            60,
        )
        assert steps == [(1, 3), (2, 3), (3, 3)]
        return found

    return use


def _numbers(found):
    return found.added, found.removed, found.changed


async def test_rows_that_are_there_more_than_once(find):
    found = await find(
        "FROM (VALUES (1), (1), (1), (2)) t(a)", "FROM (VALUES (1), (2), (2), (2), (3)) t(a)"
    )
    assert _numbers(found) == (3, 2, None)
    assert found.added_rows == [["2"], ["3"]]
    assert found.removed_rows == [["1"]]
    assert found.changed_rows == []


async def test_the_same_rows_in_another_order(find):
    found = await find("SELECT range a FROM range(5)", "SELECT 4 - range a FROM range(5)")
    assert _numbers(found) == (0, 0, None)
    assert found.added_rows == found.removed_rows == []


async def test_columns_that_identify_a_row(find):
    found = await find(
        "FROM (VALUES (1, 'x', 1.5), (2, 'y', NULL), (3, 'z', 3.5), (4, 'w', 4.5)) t(id, name, n)",
        "FROM (VALUES (1, 'x', 1.5), (2, 'y', 2.5), (3, 'Z', 3.6), (5, 'v', 5.5)) t(id, name, n)",
        "id",
    )
    assert _numbers(found) == (1, 1, 2)
    assert found.added_rows == [["5", "v", "5.5"]]
    assert found.removed_rows == [["4", "w", "4.5"]]
    rows = [(row.before, row.after, row.changed) for row in found.changed_rows]
    assert rows == [
        (["2", "y", None], ["2", "y", "2.5"], [2]),
        (["3", "z", "3.5"], ["3", "Z", "3.6"], [1, 2]),
    ]
    assert [(each.name, each.rows) for each in found.changed_columns] == [("name", 1), ("n", 2)]


async def test_two_columns_identify_a_row(find):
    found = await find(
        "FROM (VALUES (1, 2, 'a'), (2, 1, 'b')) t(x, y, v)",
        "FROM (VALUES (1, 2, 'b'), (2, 1, 'b')) t(x, y, v)",
        "x",
        "y",
    )
    assert _numbers(found) == (0, 0, 1)


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("value", ["1", "NULL"])
async def test_columns_that_do_not_identify_a_row(find, side, value):
    queries = ["SELECT 1 AS a, 1 AS b"] * 2
    queries[side] = f"FROM (VALUES ({value}, 2), ({value}, 3)) t(a, b)"
    with pytest.raises(ConnectionFailedError, match="Several rows have the same values"):
        await find(*queries, "a")


async def test_a_key_that_one_version_lacks(find):
    with pytest.raises(ConnectionFailedError, match="One of the versions has no column b"):
        await find("SELECT 1 AS a", "SELECT 1 AS a, 2 AS b", "b")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("[[1], [2]]", "[[1, 2]]"),
        ("[]::INT[]", "NULL::INT[]"),
        ("[NULL]::INT[]", "[]::INT[]"),
        ("{'a': NULL::INT}", "NULL::STRUCT(a INT)"),
        ("['NULL']", "[NULL]::VARCHAR[]"),
        ("['a, b']", "['a', 'b']"),
        ("1::VARIANT", "'1'::VARIANT"),
        ("NULL::INT", "0"),
        ("''", "NULL::VARCHAR"),
    ],
)
async def test_values_that_are_easy_to_confuse(find, before, after):
    found = await find(f"SELECT 1 AS id, {before} AS v", f"SELECT 1 AS id, {after} AS v", "id")
    assert _numbers(found) == (0, 0, 1)
    assert found.changed_rows[0].changed == [1]
    query = f"SELECT 1 AS id, {before} AS v"
    assert _numbers(await find(query, query, "id")) == (0, 0, 0)


async def test_a_wider_type_is_the_same_value(find):
    found = await find("SELECT 7::INT AS a, 1.5::FLOAT AS b", "SELECT 7::BIGINT AS a, 1.5 AS b")
    assert _numbers(found) == (0, 0, None)
    assert [column.type for column in found.columns] == ["BIGINT", "FLOAT"]


async def test_only_columns_that_both_have(find):
    found = await find("SELECT 1 AS a, 2 AS old", "SELECT 1 AS a, 3 AS new")
    assert _numbers(found) == (0, 0, None)
    assert [column.name for column in found.columns] == ["a"]
    assert found.not_compared == ["old", "new"]


async def test_no_column_in_common(find):
    with pytest.raises(ConnectionFailedError, match="no column in common"):
        await find("SELECT 1 AS a", "SELECT 1 AS b")


async def test_names_that_the_queries_use_themselves(find):
    query = 'SELECT 1 AS side, 2 AS id, 3 AS c1, {} AS "kind "" of \'"'
    found = await find(query.format(4), query.format(5), "side", "id")
    assert _numbers(found) == (0, 0, 1)
    assert [each.name for each in found.changed_columns] == ["kind \" of '"]


async def test_only_the_named_files_are_read(find):
    # Different on purpose: a file that is left out must not count.
    found = await find(
        ["SELECT 1 AS a", "SELECT 2 AS a"],
        ["SELECT 9 AS a", "SELECT 3 AS a"],
        names=lambda p: p[1:],
    )
    assert (found.added_rows, found.removed_rows, found.every_file) == ([["3"]], [["2"]], False)


async def test_a_side_without_files_to_read(find):
    found = await find("SELECT 1 AS a", "SELECT 2 AS a", names=lambda paths: [])
    assert _numbers(found) == (0, 0, None)


async def test_everything_is_read_when_a_file_is_not_found_by_its_name(find):
    found = await find(
        ["SELECT 1 AS a", "SELECT 2 AS a"],
        ["SELECT 1 AS a", "SELECT 3 AS a"],
        names=lambda paths: [paths[1], "elsewhere.parquet"],
    )
    assert _numbers(found) == (1, 1, None)
    assert found.every_file


async def test_everything_is_read_when_a_column_is_called_filename(find):
    query = "SELECT 'x' AS filename, {} AS a"
    found = await find(query.format(1), query.format(2), names=lambda paths: paths)
    assert _numbers(found) == (1, 1, None)
    assert found.every_file


async def test_few_rows_and_columns_are_returned(find, monkeypatch):
    monkeypatch.setattr(compare_module, "COLUMNS", 2)
    found = await find(
        "SELECT range a, 1 b, 1 c FROM range(0, 200)",
        "SELECT range a, 1 b, 1 c FROM range(100, 400)",
    )
    assert _numbers(found) == (200, 100, None)
    assert (len(found.added_rows), len(found.removed_rows)) == (50, 50)
    assert [len(row) for row in found.added_rows[:2]] == [2, 2]
    numbers = [int(row[0]) for row in found.added_rows]
    assert numbers == sorted(numbers)
    assert found.more_columns == 1
