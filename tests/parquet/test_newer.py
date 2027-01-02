"""Checks indexes, shapes and variants, with files that DuckDB and PyArrow write."""

import io
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tablesleuth.services.parquet.footer import describe, read_footer


def _describe(data, group=None):
    with TemporaryDirectory() as folder:
        footer = read_footer(pa.BufferReader(data), len(data))
        return describe(footer, len(data), group, folder)


@pytest.fixture
def from_duckdb(tmp_path):
    """Describe the file that DuckDB makes of a query."""

    def use(query, options="", group=None):
        path = (tmp_path / "a.parquet").as_posix()
        duckdb.execute(f"COPY ({query}) TO '{path}' (FORMAT parquet {options})")
        return _describe((tmp_path / "a.parquet").read_bytes(), group)

    return use


def test_indexes_are_counted_by_row_group():
    table = pa.table({"id": range(3000), "city": ["a", "b", "c"] * 1000})
    file = io.BytesIO()
    pq.write_table(table, file, row_group_size=1000, bloom_filter_options={"id": True})
    found = _describe(file.getvalue())
    assert [(each.bloom_filter, each.page_index) for each in found.columns] == [(3, 0), (0, 0)]
    file = io.BytesIO()
    pq.write_table(table, file, row_group_size=1000, write_page_index=True)
    found = _describe(file.getvalue())
    assert [(each.bloom_filter, each.page_index) for each in found.columns] == [(0, 3), (0, 3)]
    assert _describe(file.getvalue(), 1).columns[0].page_index == 1


def _points(where="true", kind="GEOMETRY('OGC:CRS84')"):
    return (
        f"SELECT CASE WHEN {where} THEN ('POINT(' || i || ' ' || (i * 2) || ')')::{kind} END "
        "AS place FROM range(5000) t(i)"
    )


def test_shapes_have_a_box(from_duckdb):
    options = ", GEOPARQUET_VERSION 'NONE', ROW_GROUP_SIZE 2048"
    found = from_duckdb(_points(), options)
    assert len(found.row_groups) > 1
    [column] = found.columns
    assert (column.shapes.x, column.shapes.y, column.shapes.z) == ((0, 4999), (0, 9998), None)
    assert column.shapes.kinds == ["point"]
    assert column.type == "Geometry (WGS 84 (CRS84))"
    first = from_duckdb(_points(), options, group=0).columns[0].shapes
    assert first.x[1] < 4999


def test_a_part_without_shapes_does_not_hide_the_box(from_duckdb):
    options = ", GEOPARQUET_VERSION 'NONE', ROW_GROUP_SIZE 2048"
    [column] = from_duckdb(_points("i < 10"), options).columns
    assert column.shapes.x == (0, 9)
    [column] = from_duckdb(_points("false"), options).columns
    assert column.shapes is None


def test_other_columns_have_no_shapes(from_duckdb):
    assert from_duckdb("SELECT 1 AS id").columns[0].shapes is None


def test_fields_of_a_variant(from_duckdb):
    value = "{'id': i, 'where': {'city': 'x' || i}, 'tags': [i, 2], 'typed_value': i}"
    found = from_duckdb(
        f'SELECT i AS id, {value}::JSON::VARIANT AS "some (Variant(1)) details" '
        "FROM range(1000) t(i)"
    )
    [variant] = found.variants
    assert variant.path == "some (Variant(1)) details"
    fields = {field.name: field.type for field in variant.fields}
    assert set(fields) == {"id", "where.city", "tags[]", "typed_value"}
    assert (fields["id"], fields["where.city"]) == ("Int64", "String")
    parts = [each for each in found.columns if each.path.startswith(variant.path)]
    assert variant.bytes == sum(each.bytes for each in parts)
    assert 0 < sum(field.bytes for field in variant.fields) < variant.bytes


def test_a_variant_of_one_type(from_duckdb):
    [variant] = from_duckdb("SELECT i::VARIANT AS v FROM range(1000) t(i)").variants
    assert [field.name for field in variant.fields] == [""]


def test_a_struct_that_looks_like_a_variant(from_duckdb):
    query = "SELECT {'metadata': 'a'::BLOB, 'value': 'b'::BLOB} AS v"
    assert from_duckdb(query).variants == []


def test_values_that_do_not_fit_their_column(from_duckdb):
    """DuckDB keeps these apart, in a column that the field's own one stands next to."""
    value = "{'id': i, 'mixed': CASE WHEN i % 4 = 0 THEN 'x' ELSE '5' END}"
    found = from_duckdb(f"SELECT {value}::JSON::VARIANT AS v FROM range(1000) t(i)")
    columns = {each.path: each for each in found.columns}
    fields = {field.name: field for field in found.variants[0].fields}
    for name, field in fields.items():
        own, others = (columns[f"v.typed_value.{name}.{part}"] for part in ("typed_value", "value"))
        assert field.values == own.values - own.nulls
        assert field.other_values == others.values - others.nulls
        assert field.values + field.other_values == 1000
    assert fields["mixed"].values == 1000
    # Not one of these fits. A page that only lists the columns would hide it.
    assert (fields["id"].type, fields["id"].values) == ("Int64", 0)
