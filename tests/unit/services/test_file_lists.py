"""Tests for searching a stored list of files."""

import io

import pyarrow.parquet as pq
import pytest

from tablesleuth.services.inspection.facts import pack
from tablesleuth.services.inspection.file_lists import FileQuery, search


def _file(path, size=100, **changes):
    return {
        "content": "data",
        "path": path,
        "format": "PARQUET",
        "partition": {},
        "rows": 10,
        "bytes": size,
        **changes,
    }


FILES = [
    _file("s3://lake/B.parquet", 300, partition={"day": "2026-01-02", "area": None}),
    _file("s3://lake/a.parquet", 100, partition={"day": "2026-01-01", "area": "north"}),
    _file("s3://lake/c.parquet", 100, partition={"day": "2026-01-01", "area": "north east"}),
    _file(None, 40, content="deletion vector", format=None, rows=None),
]
_, DATA = pack(FILES)


def _paths(**query):
    return [file["path"] for file in search(DATA, FileQuery(**query)).files]


def test_everything_in_order():
    page = search(DATA, FileQuery())
    assert page.contents == {"data": 3, "deletion vector": 1}
    assert (page.total, page.bytes) == (4, 540)
    assert page.files[0]["partition"] == [("day", "2026-01-02"), ("area", None)]
    labels = [file["partition_label"] for file in page.files]
    assert labels[0] == "day=2026-01-02/area is empty"
    assert labels[-1] == ""


@pytest.mark.parametrize(
    ("query", "names"),
    [
        ({"content": "data"}, "Bac"),
        ({"search": "b.PARQUET"}, "B"),
        ({"search": "north"}, "ac"),
        ({"search": "(north"}, ""),
        ({"partition": "day=2026-01-01/area=north"}, "a"),
        ({"min_bytes": 100, "max_bytes": 300}, "ac"),
        ({"content": "data", "search": "north", "min_bytes": 101}, ""),
        ({"content": "data", "sort": "bytes"}, "acB"),
        ({"content": "data", "sort": "bytes", "descending": True}, "Bac"),
        ({"content": "data", "sort": "partition"}, "acB"),
        ({"content": "data", "limit": 1, "offset": 1}, "a"),
        ({"content": "data", "offset": 9}, ""),
    ],
)
def test_searching_and_sorting(query, names):
    assert _paths(**query) == [f"s3://lake/{name}.parquet" for name in names]


def test_sizes_are_counted_for_the_rest_of_the_search():
    sizes = [0, 999_999, 1_000_000, 31_999_999, 128_000_000, 512_000_000, 10**9, 10**12]
    files = [_file(f"{size}", size) for size in sizes]
    _, data = pack([*files, _file("x", 5, content="deletion vector")])

    def counts(**query):
        page = search(data, FileQuery(**query))
        return page.total, [each.files for each in page.sizes]

    assert counts() == (9, [3, 2, 0, 1, 1, 2])
    assert counts(content="data") == (8, [2, 2, 0, 1, 1, 2])
    # The chosen size is not among them, so that the others can be chosen next.
    assert counts(content="data", min_bytes=10**6, max_bytes=32 * 10**6) == (2, [2, 2, 0, 1, 1, 2])
    found = search(data, FileQuery()).sizes
    assert (found[1].min_bytes, found[1].max_bytes, found[1].bytes) == (
        10**6,
        32 * 10**6,
        32_999_999,
    )
    assert (found[0].min_bytes, found[-1].max_bytes) == (0, None)


def test_files_without_a_number_come_last_either_way():
    for descending in (False, True):
        assert _paths(sort="rows", descending=descending)[-1] is None


def test_an_empty_list():
    _, data = pack([])
    page = search(data, FileQuery(search="x", content="data"))
    assert (page.contents, page.total, page.bytes, page.files) == ({}, 0, 0, [])


def test_a_list_from_before_a_column_was_added():
    old = pq.read_table(io.BytesIO(DATA)).drop_columns(["applies_to"])
    target = io.BytesIO()
    pq.write_table(old, target)
    page = search(target.getvalue(), FileQuery(limit=1))
    assert (page.total, page.files[0]["applies_to"]) == (4, None)
