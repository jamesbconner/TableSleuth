"""Checks where the parts of Parquet files are, with files that Spark, PyArrow and DuckDB wrote."""

import io
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tablesleuth.services.parquet import layout
from tablesleuth.services.parquet.footer import describe, read_footer

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"
TABLE = pa.table(
    {
        "id": range(3000),
        "text": [str(number % 7) for number in range(3000)],
        "list": [[number, None] for number in range(3000)],
        "none": pa.nulls(3000, pa.int32()),
    }
)


def _describe(data, group=None, size=None):
    with TemporaryDirectory() as folder:
        footer = read_footer(pa.BufferReader(data), len(data))
        return describe(footer, size or len(data), group, folder)


def _write(table=TABLE, **options):
    file = io.BytesIO()
    pq.write_table(table, file, **options)
    return file.getvalue()


def _check(data, found):
    """Check that the parts are the whole file, and that they hold what they say."""
    assert [each.start for each in found.parts] == [
        sum(each.bytes for each in found.parts[:index]) for index in range(len(found.parts))
    ]
    assert sum(each.bytes for each in found.parts) == len(data)
    assert "other" not in {each.kind for each in found.parts}
    for index, group in enumerate(found.row_groups):
        sizes = [each.bytes for each in found.parts if each.row_group == index]
        assert sum(sizes) == group.bytes


def test_every_file_from_spark_is_found_completely():
    # One of each table is enough, because each table has one writer.
    tables = [each for kind in ("delta", "iceberg") for each in (TABLES / kind).iterdir()]
    files = [next(each.rglob("*.parquet"), None) for each in tables]
    found = [each.read_bytes() for each in files if each is not None]
    assert len(found) > 15
    for data in found:
        _check(data, _describe(data))


def test_the_parts_of_a_file_from_pyarrow():
    options = {"write_page_index": True, "bloom_filter_options": {"id": True}}
    data = _write(row_group_size=1000, **options)
    found = _describe(data)
    _check(data, found)
    assert [(each.kind, each.row_group) for each in found.parts] == [
        ("header", None),
        *(("row group", group) for group in range(3)),
        ("bloom filters", None),
        ("page indexes", None),
        ("footer", None),
    ]
    # Places are of one row group, so there are none when all are shown.
    assert [each.places for each in found.columns] == [None] * 4


def test_the_parts_of_a_file_from_duckdb(tmp_path):
    path = tmp_path / "a.parquet"
    duckdb.sql(
        "COPY (SELECT range AS a, range % 5 AS b FROM range(100000)) "
        f"TO '{path.as_posix()}' (ROW_GROUP_SIZE 50000)"
    )
    data = path.read_bytes()
    found = _describe(data)
    _check(data, found)
    assert "bloom filters" in {each.kind for each in found.parts}


def test_the_places_of_columns():
    options = {"write_page_index": True, "bloom_filter_options": {"id": True}}
    data = _write(row_group_size=1000, **options)
    metadata = pq.read_metadata(io.BytesIO(data)).row_group(1)
    columns = _describe(data, 1).columns
    for index, column in enumerate(columns):
        chunk, places = metadata.column(index), column.places
        assert places.data == chunk.data_page_offset
        assert places.dictionary == chunk.dictionary_page_offset
        assert places.start == (places.dictionary or places.data)
        assert places.bloom_filter == chunk.bloom_filter_offset
        assert places.column_index
        assert places.offset_index
    # The next one starts where this one ends.
    for column, after in pairwise(columns):
        assert column.places.start + column.bytes == after.places.start
    alone = _describe(_write()).columns[0].places
    assert alone.start == 4
    assert (alone.bloom_filter, alone.column_index, alone.offset_index) == (None, None, None)


def test_levels():
    required = pa.schema([pa.field("id", pa.int64(), nullable=False), *list(TABLE.schema)[1:]])
    columns = _describe(_write(TABLE.cast(required))).columns
    assert [(each.definition_level, each.repetition_level) for each in columns] == [
        (0, 0),
        (1, 0),
        (3, 1),
        (1, 0),
    ]


def test_something_that_the_footer_does_not_mention():
    data = _write()
    length = int.from_bytes(data[-8:-4], "little") + 8
    parts = _describe(data[:-length] + b"x" * 50 + data[-length:]).parts
    assert [(each.kind, each.bytes) for each in parts][-2:] == [("other", 50), ("footer", length)]


@pytest.mark.parametrize("size", [200, 3000])
def test_places_that_can_not_be_right_are_not_shown(size):
    found = _describe(_write(), size=size)
    assert found.parts is None
    assert found.columns[0].places is None


def test_a_file_without_rows():
    parts = _describe(_write(TABLE.slice(0, 0))).parts
    assert (parts[0].kind, parts[-1].kind) == ("header", "footer")


def test_very_many_parts_are_not_looked_for(monkeypatch):
    monkeypatch.setattr(layout, "_MOST_CHUNKS", 3)
    assert _describe(_write()).parts is None


def test_a_footer_that_duckdb_can_not_read(tmp_path):
    assert layout.read_chunks(b"damaged", 4, str(tmp_path)) is None
