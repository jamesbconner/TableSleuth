"""Profiles columns with DuckDB, and checks what it says against values that are known."""

import math
from datetime import UTC, date, datetime
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.profiles import read
from tablesleuth.services.queries import duck, scans
from tests.queries.test_scans import EXPECTED, TABLES, _open, _versions, allow  # noqa: F401


@pytest.fixture
def profile(allow, tmp_path):  # noqa: F811 - pytest passes the fixture under its name
    """Write some columns to a file, and return their profiles by name."""
    allow(tmp_path)

    async def use(columns, wanted=None):
        pq.write_table(pa.table(columns), tmp_path / "a.parquet")
        scan = scans.scan_file("/fixtures/a.parquet", None, None)
        return {each.name: each for each in await _profile(scan, wanted or list(columns))}

    return use


async def _profile(scan, wanted, seen=None):
    connection = duck.open_for(scan, scans.rules())
    steps = [] if seen is None else seen

    def work(opened):
        return read.read_profiles(opened, scan, wanted, lambda *step: steps.append(step))

    return await duck.run(connection, work, 60)


def _counts(bins):
    return [each.count for each in bins]


async def test_numbers(profile):
    found = await profile(
        {
            "whole": [1, 2, 2, 5, None],
            "price": pa.array([Decimal("1.50"), Decimal("9.50"), None, None, None]),
            "same": [7] * 5,
            "none": pa.array([None] * 5, pa.int64()),
        }
    )
    whole = found["whole"]
    assert (whole.rows, whole.nulls, whole.distinct, whole.distinct_is_exact) == (5, 1, 3, True)
    assert (whole.smallest, whole.largest, whole.average) == ("1", "5", 2.5)
    assert whole.deviation == pytest.approx(math.sqrt(3))
    # One part for each number, so that those that are missing show.
    assert [(each.first, each.last, each.count) for each in whole.bins] == [
        ("1", "1", 1),
        ("2", "2", 2),
        ("3", "3", 0),
        ("4", "4", 0),
        ("5", "5", 1),
    ]
    assert [(each.value, each.count) for each in whole.top] == [("2", 2), ("1", 1), ("5", 1)]
    assert (found["price"].smallest, found["price"].quartiles[1]) == ("1.50", "5.50")
    assert (len(found["price"].bins), sum(_counts(found["price"].bins))) == (20, 2)
    assert (found["same"].bins, found["same"].distinct, found["same"].deviation) == (None, 1, 0)
    none = found["none"]
    assert (none.nulls, none.distinct, none.smallest, none.quartiles, none.top) == (
        5,
        0,
        None,
        None,
        [],
    )


async def test_many_whole_numbers_share_parts_evenly(profile):
    """With 45 numbers, parts of 2.25 would hold two or three and look uneven."""
    found = await profile({"n": list(range(100, 145)) * 2})
    assert _counts(found["n"].bins) == [6] * 15
    assert (found["n"].bins[-1].first, found["n"].bins[-1].last) == ("142", "144")


async def test_numbers_that_are_not_finite(profile):
    found = await profile(
        {
            "x": [math.nan, math.inf, 1.0, 3.0],
            "huge": [-1.7e308, 1.7e308, 1.7e308, 1.7e308],
            "only": [math.nan] * 4,
        }
    )
    x = found["x"]
    assert (x.not_finite, x.nulls, x.smallest, x.largest, x.average) == (2, 0, "1.0", "3.0", 2)
    assert sum(_counts(x.bins)) == 2
    assert (found["huge"].bins, found["huge"].deviation) == (None, None)
    assert (found["only"].not_finite, found["only"].smallest, found["only"].bins) == (4, None, None)


async def test_dates_and_times(profile):
    found = await profile(
        {
            "day": [date(2024, 2, 28), date(2024, 3, 1), None],
            "at": pa.array(
                [datetime(2024, 1, 1, tzinfo=UTC), datetime(2024, 1, 21, tzinfo=UTC), None]
            ),
            "ns": pa.array([0, 20 * 10**9, None], pa.timestamp("ns")),
            "far": pa.array([-10_000_000, 10_000_000, None], pa.date32()),
        }
    )
    assert [(each.first, each.count) for each in found["day"].bins] == [
        ("2024-02-28", 1),
        ("2024-02-29", 0),
        ("2024-03-01", 1),
    ]
    assert found["day"].quartiles[1] == "2024-02-29"
    assert found["at"].type == "TIMESTAMP WITH TIME ZONE"
    assert found["at"].bins[1].first == "2024-01-02 00:00:00"
    assert _counts(found["at"].bins) == [1, *[0] * 18, 1]
    assert _counts(found["ns"].bins) == [1, *[0] * 18, 1]
    assert (found["day"].average, found["at"].average) == (None, None)
    # Python has no such years, but DuckDB does.
    assert (found["far"].bins, found["far"].distinct) == (None, 2)


async def test_texts_and_other_types(profile):
    found = await profile(
        {
            "text": ["", "é", "x" * 300, "x" * 300, None],
            "flag": [True, True, True, False, None],
            "raw": [b"\xff", b"\xff", b"a", None, None],
            "list": [[1], [1], [], None, None],
            "inside": [{"a": 1}, {"a": 2}, None, None, None],
            'say "hi"; --': [1, 1, 1, 1, 1],
        }
    )
    text = found["text"]
    assert (text.shortest, text.longest, text.empty, text.distinct) == (0, 300, 1, 3)
    assert (text.top[0].value, text.top[0].count) == ("x" * 200 + "…", 2)
    assert [(each.value, each.count) for each in found["flag"].top] == [("true", 3), ("false", 1)]
    assert found["raw"].top[0].value == r"\xFF"
    for name, nulls in (("list", 2), ("inside", 3)):
        nested = found[name]
        assert (nested.nulls, nested.distinct, nested.smallest, nested.top) == (
            nulls,
            None,
            None,
            None,
        )
    assert found['say "hi"; --'].distinct == 1


async def test_too_many_different_values(profile, monkeypatch):
    monkeypatch.setattr(read, "COUNTED", 500)
    found = (await profile({"n": range(1000)}))["n"]
    assert (found.top, found.distinct_is_exact) == (None, False)
    assert found.distinct == pytest.approx(1000, rel=0.1)
    assert found.distinct <= 1000


async def test_too_little_memory_to_count(profile, monkeypatch):
    """The rest of the profile is still there."""
    rows = read._Reader._rows

    def fail(self, what, then=""):
        if "GROUP BY" in then:
            raise duck.duckdb.OutOfMemoryException("too much")
        return rows(self, what, then)

    monkeypatch.setattr(read._Reader, "_rows", fail)
    found = (await profile({"n": [1, 2]}))["n"]
    assert (found.top, found.distinct_is_exact, found.largest) == (None, False, "2")


async def test_only_the_wanted_columns(profile):
    columns = {"a": [1], "b": [2]}
    assert list(await profile(columns, ["b", "b"])) == ["b"]
    with pytest.raises(ConnectionFailedError, match="There is no column c here"):
        await profile(columns, ["a", "c"])


@pytest.mark.parametrize(
    "name", ["iceberg/v2_position_deletes", "iceberg/v2_equality_deletes", "delta/deletion_vectors"]
)
async def test_deleted_rows_are_left_out(allow, name):  # noqa: F811
    allow(TABLES)
    table = await _open(f"/fixtures/{name}")
    assert name in EXPECTED
    for version, answer in _versions(name).items():
        if not answer["rows"]:
            continue
        steps = []
        [found] = await _profile(scans.scan_table(table, version), ["id"], steps)
        assert (found.rows, found.nulls) == (answer["rows"], 0)
        assert found.average * found.rows == pytest.approx(answer["sum_id"])
        assert sum(_counts(found.bins)) == answer["rows"]
        assert steps == [(0, 3), (1, 3), (2, 3)]
