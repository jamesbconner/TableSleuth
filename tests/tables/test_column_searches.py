"""Checks how many files a search for one value has to open."""

import json
import random
import struct
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake
from pyiceberg.expressions import EqualTo
from pyiceberg.manifest import DataFile, DataFileContent, FileFormat
from pyiceberg.partitioning import PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.typedef import Record
from pyiceberg.types import (
    BinaryType,
    DecimalType,
    DoubleType,
    GeometryType,
    ListType,
    LongType,
    NestedField,
    StringType,
    StructType,
)

from tablesleuth.services.inspection import (
    column_searches,
    delta_columns,
    iceberg,
    iceberg_columns,
)
from tablesleuth.services.inspection.column_searches import ColumnFiles, find_searches
from tablesleuth.services.storage import LocationRules, iceberg_io
from tablesleuth.services.tables import open as open_module

TABLES = Path(__file__).parents[1] / "fixtures" / "tables"


def _array(values, kind=None):
    return pa.chunked_array([pa.array(values, kind or pa.int64())])


def _search(low, high, **more):
    column = ColumnFiles(
        id=None,
        path="a",
        low=_array(low),
        high=_array(high),
        empty=more.get("empty", [False] * len(low)),
        parts=more.get("parts"),
    )
    sizes = more.get("sizes", [1] * len(low))
    specs = more.get("specs", [0] * len(low))
    [found] = find_searches([column], sizes, specs, 0).columns
    return found


@pytest.mark.parametrize("seed", range(300))
def test_every_file_that_can_have_the_value_counts(seed):
    """Compare with looking at each pair of files."""
    pick = random.Random(seed)
    files = [
        (
            pick.choice([None, *range(13)]),
            pick.randint(0, 5),
            pick.choice([None, "x", "y"]),
            pick.randint(0, 1),
            pick.randint(1, 9),
        )
        for _ in range(pick.randint(1, 12))
    ]
    low = [start for start, *_ in files]
    high = [None if start is None else start + more for start, more, *_ in files]
    parts, specs, sizes = ([each[place] for each in files] for place in (2, 3, 4))
    found = _search(low, high, parts=parts, specs=specs, sizes=sizes)

    places = {value: place for place, value in enumerate(sorted({*low, *high} - {None}), 1)}
    last = len(places)
    ranges = [
        (0, last) if start is None else (places[start], places[end])
        for start, end in zip(low, high, strict=True)
    ]

    def opens(asked, other):
        middle = sum(ranges[asked]) / 2
        if not ranges[other][0] <= middle <= ranges[other][1]:
            return False
        same_spec = specs[asked] == specs[other] and None not in (parts[asked], parts[other])
        return not same_spec or parts[asked] == parts[other]

    every = range(len(files))
    asked = [place for place in every if low[place] is not None] or every
    pairs = [(a, b) for a in asked for b in every if opens(a, b)]
    assert found.files == pytest.approx(len(pairs) / len(asked))
    assert found.part == pytest.approx(sum(sizes[b] for _, b in pairs) / len(asked) / sum(sizes))


def test_files_without_limits_are_always_opened_and_empty_ones_never():
    found = _search([1, 5, None, None], [2, 6, None, None], empty=[False, False, False, True])
    # Each search opens the third file too. The last one only has nulls.
    assert (found.files, found.without_limits) == (2, 1)
    only_nulls = _search([None, None], [None, None], empty=[True, True])
    assert (only_nulls.files, only_nulls.part, only_nulls.without_limits) == (0, 0, 0)
    nothing = _search([None, None], [None, None])
    assert (nothing.files, nothing.part, nothing.without_limits) == (2, 1, 2)
    # The smallest value can't be larger than the largest.
    assert _search([9, 1], [1, 2]).without_limits == 1


@pytest.fixture
def rules(monkeypatch):
    found = LocationRules.parse(f"/fixtures={TABLES}")
    for module in (iceberg_io, open_module):
        monkeypatch.setattr(module, "rules", lambda: found)


def _of_iceberg(table):
    snapshot = str(table.current_snapshot().snapshot_id)
    manifests = iceberg.list_manifests(table, snapshot)
    columns = iceberg.choose_columns(table, snapshot, manifests)
    found = [iceberg.read_manifest(table, each, columns)[1] for each in manifests]
    return iceberg.find_column_searches(found, columns)


def _planned(table, column):
    """Ask PyIceberg which files it opens for a value from the middle of each file."""
    counts = []
    for task in table.scan().plan_files():
        with table.io.new_input(task.file.file_path).open() as file:
            values = pq.read_table(file)
        ids = [int(field.metadata[b"PARQUET:field_id"]) for field in values.schema]
        found = sorted(values.column(ids.index(column.id)).drop_null().to_pylist())
        wanted = EqualTo(column.path, found[len(found) // 2])
        counts.append(len(list(table.scan(row_filter=wanted).plan_files())))
    return sum(counts) / len(counts)


@pytest.mark.usefixtures("rules")
@pytest.mark.parametrize(
    ("name", "column", "near"),
    [
        ("v1_copy_on_write", "category", 0),
        ("v2_position_deletes", "id", 0),
        ("v3_default_values", "category", 0.01),
        # Partitioned by category and bucket(4, id).
        ("v2_evolved", "category", 0),
        ("v2_evolved", "id", 1),
        # The limits of this one say less, so it depends on which value is asked for.
        ("v2_evolved", "total", 3),
    ],
)
def test_it_is_what_an_engine_opens(name, column, near):
    table = open_module.open_iceberg(f"/fixtures/iceberg/{name}")
    found = {each.path: each for each in _of_iceberg(table).columns}[column]
    assert found.files == pytest.approx(_planned(table, found), abs=near)


@pytest.mark.usefixtures("rules")
def test_columns_that_older_files_lack_and_their_sizes():
    found = _of_iceberg(open_module.open_iceberg("/fixtures/iceberg/v2_evolved"))
    note = next(each for each in found.columns if each.path == "note")
    # Five files are from before the column. An engine has to open them, to be sure.
    assert (found.files, note.files, note.without_limits, note.bytes) == (25, 25, 5, None)
    assert all(each.bytes > 0 for each in found.columns if each.path != "note")
    nested = _of_iceberg(open_module.open_iceberg("/fixtures/iceberg/v2_branches"))
    searched = {each.path: each.files for each in nested.columns}
    assert searched == {
        "id": 1,
        "address.city": 3,
        "address.zip": 3,
        "tags.element.name": None,
    }


def _of_delta(name):
    table = DeltaTable(TABLES / "delta" / name)
    fields = _fields(table)
    files = pa.table(table.get_add_actions())
    columns, left_out = delta_columns.read_columns(files, fields)
    sizes = files["size_bytes"].to_pylist()
    found = find_searches(columns, sizes, [0] * len(sizes), left_out)
    return found, {each.path: each for each in found.columns}


def _fields(table):
    return json.loads(table.schema().to_json())["fields"]


def test_an_ordered_delta_table():
    found, columns = _of_delta("clustered")
    assert found.files == 38
    assert columns["id"].files < 3
    assert columns["id"].part < 0.1
    assert columns["other"].files == 38


def test_partitions_and_renamed_columns_of_a_delta_table():
    _, columns = _of_delta("partitioned")
    # One file has no area, so it is never opened for one.
    assert {name: each.files for name, each in columns.items()} == {"id": 1, "area": 1, "day": 1}
    assert all(each.without_limits == 0 for each in columns.values())
    _, columns = _of_delta("column_mapping")
    assert columns["id"].files == 1
    _, columns = _of_delta("variant")
    assert (columns["id"].files, columns["details"].files) == (1, None)


def test_types_that_delta_never_has_limits_for(tmp_path):
    data = pa.table({"flag": [True, False], "raw": [b"a", b"b"], "id": [1, 2]})
    write_deltalake(tmp_path, data)
    _, columns = _of_delta(tmp_path)
    assert {name: each.without_limits for name, each in columns.items()} == {
        "flag": None,
        "raw": None,
        "id": 0,
    }
    assert columns["raw"].files == 1


def test_too_many_columns_are_left_out(monkeypatch):
    monkeypatch.setattr(delta_columns, "MOST_VALUES", 38)
    found, columns = _of_delta("clustered")
    assert found.left_out == 2
    assert [each.files is None for each in columns.values()] == [False, True, True]


def _file(**more):
    given = {
        "content": DataFileContent.DATA,
        "file_path": "a.parquet",
        "file_format": FileFormat.PARQUET,
        "partition": Record(),
        "record_count": 2,
        "file_size_in_bytes": 10,
        "column_sizes": {},
        "value_counts": {},
        "null_value_counts": {},
        "nan_value_counts": {},
        "lower_bounds": {},
        "upper_bounds": {},
    }
    return DataFile.from_args(**{**given, **more}, _table_format_version=2)


class _Manifest:
    partition_spec_id = 0
    added_files_count = 2
    existing_files_count = None


class _Table:
    def specs(self):
        return {0: PartitionSpec()}


def _read(kind, *limits, **more):
    """Return the limits of a column as they are kept, or None when it can't be searched."""
    schema = Schema(NestedField(1, "a", kind))
    columns = iceberg_columns.choose_columns(schema, [_Manifest()])
    files = [_file(lower_bounds={1: each}, upper_bounds={1: each}, **more) for each in limits]
    found = iceberg_columns.read_columns(_Table(), _Manifest(), files, columns)
    [column] = iceberg_columns.join_columns([found], columns).columns
    return None if column.low is None else column.low.to_pylist()


def test_limits_of_every_kind():
    whole, real = struct.Struct("<i").pack, struct.Struct("<f").pack
    # These were written before the type was widened, or are damaged.
    assert _read(LongType(), whole(-5), struct.pack("<q", 2**40), b"x") == [-5, 2**40, None]
    assert _read(DoubleType(), real(0.5), struct.pack("<d", float("nan"))) == [0.5, None]
    assert _read(DecimalType(9, 2), b"\x01\x00", b"\xff") == [Decimal("2.56"), Decimal("-0.01")]
    assert _read(StringType(), "é".encode(), b"z") == ["é".encode(), b"z"]
    assert _read(BinaryType(), b"\xff") == [b"\xff"]
    assert _read(GeometryType(), b"1") is None
    assert _read(ListType(2, StringType()), b"1") is None


def test_nothing_to_find_in_a_file():
    schema = Schema(NestedField(1, "s", StructType(NestedField(2, "a", DoubleType()))))
    columns = iceberg_columns.choose_columns(schema, [_Manifest()])
    files = [
        _file(value_counts={2: 2}, null_value_counts={2: 2}),
        _file(value_counts={2: 2}, null_value_counts={2: 1}),
        _file(value_counts={2: 2}, nan_value_counts={2: 2}),
        _file(),
        _file(record_count=0),
        _file(content=DataFileContent.POSITION_DELETES),
    ]
    found = iceberg_columns.read_columns(_Table(), _Manifest(), files, columns)
    every = iceberg_columns.join_columns([found], columns)
    [column], sizes = every.columns, every.sizes
    assert column.path == "s.a"
    assert column.empty == [True, False, True, False, True]
    assert len(sizes) == 5
    assert column_searches.find_searches([column], sizes, [0] * 5, 0).columns[0].files == 2


def test_the_limit_goes_by_the_files_that_there_are(monkeypatch):
    """Manifests of format v1 needn't say how many files they have."""
    monkeypatch.setattr(iceberg_columns, "MOST_VALUES", 9)
    schema = Schema(*(NestedField(number, f"c{number}", LongType()) for number in range(1, 7)))
    manifest = _Manifest()
    manifest.added_files_count = None
    columns = iceberg_columns.choose_columns(schema, [manifest] * 3)
    assert len(columns.searched) == 6
    sizes = {1: 5, 6: 7}
    some, most = [_file(column_sizes=sizes)], [_file(column_sizes=sizes)] * 3
    deletes = [_file(content=DataFileContent.POSITION_DELETES)]
    found = [
        iceberg_columns.read_columns(_Table(), manifest, each, columns)
        for each in (some, most, deletes)
    ]
    # One manifest alone is never read for more than the limit.
    assert [each.files.num_columns for each in found] == [2 + 4 * 6, 2 + 4 * 3, 2 + 4 * 6]
    every = iceberg_columns.join_columns(found, columns)
    assert [each.low is not None for each in every.columns] == [True, True, *[False] * 4]
    assert (len(every.sizes), every.left_out) == (4, 4)
    # Sizes are known for those that were left out too, unless a file doesn't say.
    assert [each.bytes for each in every.columns] == [20, None, None, None, None, 28]
