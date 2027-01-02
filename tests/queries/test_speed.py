"""Measures queries on the test tables, whose files and rows are known."""

import json
import random
import shutil
from pathlib import Path

import duckdb
import pytest

from tablesleuth.schemas.speed import Measured, SpeedInputs, SpeedResults
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import duck
from tablesleuth.services.queries.duck import Scan
from tablesleuth.services.speed.kinds import KINDS
from tablesleuth.services.speed.measure import measure
from tablesleuth.services.storage import LocationRules

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"


@pytest.fixture
def test_speed(tmp_path):
    """Compare two versions of a Delta test table. Returns the results, and the progress."""

    def use(name, versions, kind, column=None, comparison=None, value=None, runs=5, sql=None):
        folder = tmp_path / name
        if not folder.exists():
            shutil.copytree(TABLES / "delta" / name, folder)
        rules = LocationRules.parse(f"/fixtures={tmp_path}")
        scans = tuple(
            Scan("delta_scan(?, version = ?)", [folder.as_posix(), each], folder.as_posix())
            for each in versions
        )
        inputs = SpeedInputs(column=column, comparison=comparison, value=value, sql=sql)
        steps = []
        with duck.open_for(scans[0], rules, cached=False) as connection:
            found = measure(
                connection, scans, KINDS[kind], inputs, runs, lambda *done: steps.append(done)
            )
        return found, steps

    use.__test__ = False
    return use


def _files(name, version):
    """The data files that a version's log leaves."""
    kept = {}
    for number in range(version + 1):
        log = TABLES / "delta" / name / "_delta_log" / f"{number:020}.json"
        actions = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        # First these, because a file that gets a deletion vector is in both.
        for action in actions:
            if "remove" in action:
                kept.pop(action["remove"]["path"], None)
        for action in actions:
            if "add" in action:
                kept[action["add"]["path"]] = action["add"]["size"]
    return kept


def _versions(name):
    return len(list((TABLES / "delta" / name / "_delta_log").glob("0*.json")))


def test_a_compacted_version_reads_fewer_files(test_speed):
    last = _versions("compacted") - 1
    counts = [len(_files("compacted", version)) for version in range(last + 1)]
    before = counts.index(max(counts))
    after = next(v for v in range(before, last + 1) if counts[v] == min(counts[before:]))
    assert counts[after] < counts[before]
    found, steps = test_speed("compacted", (before, after), "read_column", "id")
    assert found.before.files == counts[before]
    assert found.after.files == counts[after]
    assert found.after.requests < found.before.requests
    assert 0 < found.after.bytes < found.before.bytes
    assert len(found.before.times_ms) == len(found.after.times_ms) == 5
    assert steps == [(done, 12) for done in range(12)]


def test_more_runs(test_speed):
    found, steps = test_speed("compacted", (0, 1), "read_column", "id", runs=10)
    assert len(found.before.times_ms) == len(found.after.times_ms) == 10
    assert steps[-1] == (21, 22)


@pytest.mark.parametrize("kind", ["read_column", "group", "distinct", "range"])
def test_a_version_is_the_same_as_itself(test_speed, kind):
    found, _ = test_speed("compacted", (1, 1), kind, "category")
    assert found.same_answer
    # Nothing is left in memory from one run to the next.
    assert found.before.bytes == found.after.bytes > 0


def _rows(version):
    with duckdb.connect() as connection:
        connection.load_extension("delta")
        path = (TABLES / "delta/compacted").as_posix()
        return connection.execute(
            "SELECT * FROM delta_scan(?, version = ?)", [path, version]
        ).fetchall()


def test_counts_of_the_other_kinds(test_speed):
    rows = _rows(1)
    found, _ = test_speed("compacted", (1, 1), "distinct", "category")
    assert found.before.answer == len({category for _, category, _ in rows} - {None})
    for column in ("id", "category", "amount"):
        found, _ = test_speed("compacted", (1, 1), "range", column)
        assert found.before.answer == len(rows)
        assert found.before.files == len(_files("compacted", 1))


def test_the_average_does_not_make_equal_rows_different(test_speed):
    """Compaction changes the order of the rows, and with it the last digits of an average."""
    last = _versions("compacted") - 1
    found, _ = test_speed("compacted", (last - 1, last), "range", "amount")
    assert found.same_answer


def test_your_own_query(test_speed):
    found, _ = test_speed("compacted", (1, 1), "own", sql="SELECT * FROM this_table WHERE id = 5")
    assert found.before.answer == 1
    # Filters still skip files.
    assert 0 < found.before.files < len(_files("compacted", 1))
    both = "WITH a AS (SELECT id FROM this_table) SELECT id, id FROM a ORDER BY 1 LIMIT 7"
    found, _ = test_speed("compacted", (0, 1), "own", sql=both)
    assert found.after.answer == 7


@pytest.mark.parametrize(
    ("sql", "says"),
    [
        ("SELECT nope FROM this_table", '^DuckDB can.t run the query. Binder Error: .*"nope"'),
        ("SELECT CAST(category AS INT) FROM this_table", "^A value in the table doesn't fit"),
        ("DESCRIBE this_table", "nothing to measure"),
    ],
)
def test_what_is_wrong_with_your_own_query(test_speed, sql, says):
    with pytest.raises(ConnectionFailedError, match=says) as raised:
        test_speed("compacted", (1, 1), "own", sql=sql)
    assert "delta_scan" not in str(raised.value)


def test_only_matching_files_are_read(test_speed):
    found, _ = test_speed("compacted", (1, 1), "find_rows", "id", "=", "5")
    assert found.before.answer == 1
    assert 0 < found.before.files < len(_files("compacted", 1))
    found, _ = test_speed("compacted", (1, 1), "find_rows", "id", "<", "-1")
    assert (found.before.answer, found.before.files) == (0, 0)


def test_different_rows_are_noticed(test_speed):
    found, _ = test_speed("deletion_vectors", (1, 3), "read_column", "id")
    assert not found.same_answer
    assert found.before.answer != found.after.answer


def test_a_column_that_became_wider(test_speed):
    last = _versions("type_widening") - 1
    with duckdb.connect() as connection:
        connection.load_extension("delta")
        path = (TABLES / "delta" / "type_widening").as_posix()
        columns = connection.execute(
            "DESCRIBE SELECT * FROM delta_scan(?, version = 1)", [path]
        ).fetchall()
    name = next(name for name, kind, *_ in columns if kind == "INTEGER")
    found, _ = test_speed("type_widening", (1, last), "find_rows", name, ">=", "0")
    assert found.before.answer > 0


@pytest.mark.parametrize("value", ["5.5", "x", "", "99999999999999999999999"])
def test_a_value_is_never_rounded(test_speed, value):
    with pytest.raises(ConnectionFailedError, match="not one that a BIGINT column can have"):
        test_speed("compacted", (1, 1), "find_rows", "id", "=", value)


def test_days_are_not_cut_off(test_speed):
    found, _ = test_speed("partitioned", (1, 1), "find_rows", "day", ">", "1999-01-01")
    assert found.before.answer > 0
    with pytest.raises(ConnectionFailedError, match="DATE"):
        test_speed("partitioned", (1, 1), "find_rows", "day", ">", "1999-01-01 10:00:00")


def test_a_value_is_not_sql(test_speed):
    found, _ = test_speed("compacted", (1, 1), "find_rows", "category", "=", "' OR 1=1 --")
    assert found.before.answer == 0


def test_a_missing_column(test_speed):
    with pytest.raises(ConnectionFailedError, match='no column id" FROM x --'):
        test_speed("compacted", (1, 1), "read_column", 'id" FROM x --')


def test_conditions_need_comparable_values(test_speed):
    with pytest.raises(ConnectionFailedError, match="can't be found"):
        test_speed("variant", (1, 1), "find_rows", "details", "=", "1")


def _results(before, after):
    def measured(times):
        return Measured(times_ms=times, files=1, row_groups=1, bytes=1, requests=1, answer=1)

    return SpeedResults(before=measured(before), after=measured(after), same_answer=True)


@pytest.mark.parametrize(
    ("before", "after", "faster"),
    [
        ([10, 11, 12, 13, 14], [5, 6, 7, 8, 9], "after"),
        ([5, 6, 7, 8, 9], [10, 11, 12, 13, 14], "before"),
        ([10, 11, 12, 13, 14], [5, 6, 7, 8, 10], None),
        ([10, 11, 12, 13, 14], [5, 6, 7, 8, 10.5], None),
        ([10] * 5, [10] * 5, None),
        # Too few to tell, whatever they are.
        ([10, 11, 12], [1, 2, 3], None),
        # One slow moment doesn't hide the difference, when there are more runs.
        ([*range(20, 30)], [*range(1, 10), 99], "after"),
        ([*range(20, 30)], [*range(1, 7), 96, 97, 98, 99], None),
    ],
)
def test_which_is_faster(before, after, faster):
    assert _results(before, after).faster == faster


def test_the_middle_time():
    assert _results([3, 9, 1], [1]).before.median_ms == 3


@pytest.mark.parametrize("runs", [5, 10, 20])
def test_chance_rarely_looks_like_a_difference(runs):
    """Both versions are as fast here, so every difference that is found is a mistake."""
    numbers = random.Random(1)

    def times():
        return [numbers.random() for _ in range(runs)]

    wrong = sum(_results(times(), times()).faster is not None for _ in range(5000))
    assert 0 < wrong / 5000 < 0.015
