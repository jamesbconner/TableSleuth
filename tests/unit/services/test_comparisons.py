"""Compares file lists that no test table has."""

from tablesleuth.services.inspection import comparisons
from tablesleuth.services.inspection.comparisons import compare_files, files_to_read
from tablesleuth.services.inspection.facts import FILES, pack
from tablesleuth.services.inspection.schemas import Change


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


def _to_read(old, new, changes=()):
    found = files_to_read(pack(old)[1], pack(new)[1], changes)
    return found.before, found.after, found.files, found.bytes


def test_only_files_that_differ_are_read():
    old = [_file("a"), _file("b", bytes=5), _file("c")]
    assert _to_read(old, [*old[1:], _file("d", bytes=7)]) == (["a"], ["d"], 2, 1007)
    assert _to_read(old, old) == ([], [], 0, 0)


def test_files_whose_deletes_differ_are_read():
    old = [_file("a"), _file("b"), _vector("v1", "b", 2)]
    new = [_file("a"), _file("b"), _vector("v1", "b", 2), _vector("v2", "a", 3)]
    assert _to_read(old, new) == (["a"], ["a"], 2, 2040)
    # Newer writers say which file a position delete file is for.
    deletes = _file("p", "position deletes", applies_to="b", bytes=30)
    assert _to_read(old[:2], [*old[:2], deletes]) == (["b"], ["b"], 2, 2030)


def test_deletes_that_can_be_for_any_file():
    old = [_file("a"), _file("b")]
    for content in ("position deletes", "equality deletes"):
        deletes = _file("p", content, bytes=30)
        assert _to_read(old, [*old, deletes]) == (None, None, 4, 4030)
        # The same in both, they change nothing in files that are the same.
        new = [_file("b"), deletes]
        assert _to_read([*old, deletes], new) == (["a"], [], 1, 1000)


def test_a_file_that_is_there_twice():
    assert _to_read([_file("a")], [_file("a"), _file("a")]) == (None, None, 3, 3000)


def test_schemas_that_give_the_same_files_other_values():
    files = [_file("a")]
    for changes in (
        None,
        [Change("type", "x")],
        [Change("renamed", "x")],
        [Change("added", "x.y")],
        [Change("dropped", "x"), Change("added", "x")],
    ):
        assert _to_read(files, files, changes) == (None, None, 2, 2000)
    harmless = [Change("added", "x"), Change("dropped", "y"), Change("comment", "z")]
    assert _to_read(files, files, [*harmless, Change("reordered", None)]) == ([], [], 0, 0)


def test_too_many_names_to_compare(monkeypatch):
    monkeypatch.setattr(comparisons, "_MOST_COMPARED", 3)
    old = [_file("a"), _file("b"), _file("c")]
    assert _to_read(old, old[1:]) == (["a"], [], 1, 1000)
    assert _to_read(old, old[2:]) == (None, None, 4, 4000)
