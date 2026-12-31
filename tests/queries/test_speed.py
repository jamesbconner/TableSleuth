"""Measures queries on the test tables, whose files and rows are known."""

import json
import shutil
from pathlib import Path

import duckdb
import pytest

from tablesleuth.schemas.speed import Measured, SpeedInputs, SpeedResults
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import duck
from tablesleuth.services.queries.duck import Scan
from tablesleuth.services.speed.kinds import KINDS
from tablesleuth.services.speed.measure import COUNTED, RUNS, measure
from tablesleuth.services.storage import LocationRules

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"


@pytest.fixture
def test_speed(tmp_path):
    """Compare two versions of a Delta test table. Returns the results, and the progress."""

    def use(name, versions, kind, column, comparison=None, value=None):
        folder = tmp_path / name
        if not folder.exists():
            shutil.copytree(TABLES / "delta" / name, folder)
        rules = LocationRules.parse(f"/fixtures={tmp_path}")
        scans = tuple(
            Scan("delta_scan(?, version = ?)", [folder.as_posix(), each], folder.as_posix())
            for each in versions
        )
        inputs = SpeedInputs(column=column, comparison=comparison, value=value)
        steps = []
        with duck.open_for(scans[0], rules, cached=False) as connection:
            found = measure(
                connection, scans, KINDS[kind], inputs, lambda *done: steps.append(done)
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
    assert len(found.before.times_ms) == len(found.after.times_ms) == COUNTED
    assert steps == [(done, 2 * RUNS) for done in range(2 * RUNS)]


@pytest.mark.parametrize("kind", ["read_column", "group"])
def test_a_version_is_the_same_as_itself(test_speed, kind):
    found, _ = test_speed("compacted", (1, 1), kind, "category")
    assert found.same_answer
    # Nothing is left in memory from one run to the next.
    assert found.before.bytes == found.after.bytes > 0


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


@pytest.mark.parametrize(
    ("before", "after", "faster"),
    [
        ([10, 11, 12], [5, 6, 9], "after"),
        ([5, 6, 9], [10, 11, 12], "before"),
        ([10, 11, 12], [5, 6, 10], None),
        ([10, 11, 12], [5, 6, 10.5], None),
    ],
)
def test_overlapping_times_are_no_clear_difference(before, after, faster):
    def measured(times):
        return Measured(times_ms=times, files=1, row_groups=1, bytes=1, requests=1, answer=1)

    results = SpeedResults(before=measured(before), after=measured(after), same_answer=True)
    assert results.faster == faster
    assert results.before.median_ms == before[1]
