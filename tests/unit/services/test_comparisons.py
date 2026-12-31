"""Compares file lists that no test table has."""

from tablesleuth.services.inspection.comparisons import compare_files
from tablesleuth.services.inspection.facts import FILES, pack


def _file(path, content="data", **more):
    empty = dict.fromkeys(FILES.names) | {"partition": {}, "rows": 100, "bytes": 1000}
    return {**empty, "path": path, "content": content, **more}


def _vector(path, applies_to, rows, **more):
    return _file(path, "deletion vector", applies_to=applies_to, rows=rows, bytes=40, **more)


def _compare(old, new, change=None):
    return compare_files(pack(old)[1], pack(new)[1], change, 50, 0)


def _changes(old, new):
    return [
        (each["change"], each["path"], each["deleted_before"], each["deleted_after"])
        for each in _compare(old, new).files
    ]


def test_vectors_in_the_same_file_are_told_apart():
    old = [_file("a"), _file("b"), _vector("v1", "a", 1), _vector("v1", "b", 2)]
    new = [_file("a"), _file("b"), _vector("v2", "a", 3), _vector("v1", "b", 2)]
    assert _changes(old, new) == [("deletes changed", "a", 1, 3)]
    assert _compare(old, new).unchanged == 2


def test_vectors_inside_the_log_are_told_apart():
    old = [_file("a"), _vector(None, "a", 1, inline_id="x")]
    new = [_file("a"), _vector(None, "a", 1, inline_id="y")]
    assert _changes(old, new) == [("deletes changed", "a", 1, 1)]
    assert _changes(old, old) == []


def test_deletes_that_are_gone():
    old = [_file("a"), _vector("v1", "a", 7)]
    assert _changes(old, [_file("a")]) == [("deletes changed", "a", 7, 0)]


def test_a_rewritten_file_takes_its_vector_with_it():
    old = [_file("a"), _vector("v1", "a", 7)]
    found = _compare(old, [_file("b", rows=93)])
    assert [
        (each.change, each.content, each.files, each.rows, each.bytes) for each in found.groups
    ] == [
        ("added", "data", 1, 93, 1000),
        ("removed", "data", 1, 100, 1000),
        ("removed", "deletion vector", 1, 7, 40),
    ]
    assert (found.unchanged, found.total) == (0, 3)


def test_unknown_rows_have_no_total():
    [group] = _compare([], [_file("a", rows=None), _file("b")]).groups
    assert (group.files, group.rows) == (2, None)


def test_empty_lists():
    assert _compare([], []).groups == []
