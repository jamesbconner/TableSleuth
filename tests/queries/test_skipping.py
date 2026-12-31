"""Compares what a check says can be skipped with the rows that are really there."""

import random
from datetime import date, datetime, timedelta
from decimal import Decimal

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import duck
from tablesleuth.services.queries.duck import Scan
from tablesleuth.services.skipping.check import check
from tablesleuth.services.storage import LocationRules

ROWS, GROUP = 20_000, 5_000


@pytest.fixture
def look(tmp_path):
    """Write a file, and check it for a value."""

    def use(table, column, value, **options):
        path = tmp_path / "a.parquet"
        if table is not None:
            pq.write_table(table, path, row_group_size=GROUP, data_page_size=4096, **options)
        scan = Scan(
            "read_parquet(?, hive_partitioning = false)", [path.as_posix()], path.as_posix()
        )
        rules = LocationRules.parse(f"/fixtures={tmp_path}")
        with duck.open_for(scan, rules) as connection:
            return check(connection, scan, column, value)

    return use


def _sorted():
    return pa.table({"id": range(ROWS)})


def test_each_step_narrows_it_down(look):
    found = look(_sorted(), "id", "12345", write_page_index=True)
    assert (found.row_groups, found.rows, found.by_limits) == (4, ROWS, 3)
    assert (found.with_page_index, found.with_bloom_filter) == (1, 0)
    assert found.pages > 1
    assert found.by_page_index == found.pages - 1
    assert 0 < found.rows_left < GROUP


def test_without_indexes(look):
    found = look(_sorted(), "id", "12345")
    assert (found.with_page_index, found.pages, found.rows_left) == (0, 0, GROUP)


def test_a_value_beyond_the_limits(look):
    found = look(_sorted(), "id", "-1", write_page_index=True, bloom_filter_options={"id": True})
    assert (found.by_limits, found.with_bloom_filter, found.rows_left) == (4, 0, 0)


def test_a_bloom_filter_knows_what_limits_do_not(look):
    even = pa.table({"id": [2 * (x * 7919 % ROWS) for x in range(ROWS)]})
    found = look(even, "id", "10001", bloom_filter_options={"id": True})
    assert (found.by_limits, found.with_bloom_filter) == (0, 4)
    # It can be wrong about a few, but only by not ruling them out.
    assert found.by_bloom_filter >= 3


@pytest.mark.parametrize("name", ["whole", "decimal", "float", "text", "day", "moment", "nulls"])
def test_nothing_with_the_value_is_skipped(look, name):
    numbers = random.Random(1)
    base = [numbers.randrange(3000) + 1000 * (row // GROUP) for row in range(ROWS)]
    start = datetime(1969, 1, 1)
    column = {
        "whole": lambda x: x - 1500,
        "decimal": lambda x: Decimal(x) / 100,
        "float": lambda x: x / 4 - 100,
        "text": lambda x: f"é{x}" * 30,
        "day": lambda x: date(1968, 1, 1) + timedelta(x),
        "moment": lambda x: start + timedelta(minutes=x),
        "nulls": lambda x: None if x % 3 else x,
    }[name]
    values = pa.array([column(x) for x in base])
    table = pa.table({"it": values})
    options = {"write_page_index": True, "bloom_filter_options": {"it": True}}
    wanted = [each for each in values.unique().to_pylist() if each is not None]
    if name == "text":
        wanted = [each for each in wanted if len(each) <= 200]
    pq_written = False
    for value in numbers.sample(wanted, 6):
        found = look(None if pq_written else table, "it", str(value), **options)
        pq_written = True
        matches = pc.equal(values, pa.scalar(value, values.type))
        groups = sum(bool(pc.any(matches.slice(at, GROUP)).as_py()) for at in range(0, ROWS, GROUP))
        assert found.row_groups - found.by_limits - found.by_bloom_filter >= groups > 0
        assert found.rows_left >= pc.sum(matches).as_py()


def test_minus_zero_is_zero(look):
    table = pa.table({"it": pa.array([-0.0] * 100)})
    options = {"write_page_index": True, "bloom_filter_options": {"it": True}}
    for value in ("0", "-0.0"):
        assert look(table, "it", value, **options).rows_left == 100


@pytest.mark.parametrize(
    ("column", "value", "says"),
    [
        ("other", "1", "no column other"),
        ("id", "1.5", "not one that a BIGINT column can have"),
        ("list", "1", "can't be looked for"),
    ],
)
def test_what_can_not_be_checked(look, column, value, says):
    table = pa.table({"id": [1], "list": [[1]]})
    with pytest.raises(ConnectionFailedError, match=says):
        look(table, column, value)


def test_a_column_named_like_a_field(look):
    table = pa.table({"a": [{"b": 1}], "a, b": [5]})
    with pytest.raises(ConnectionFailedError, match="several columns"):
        look(table, "a, b", "5")
