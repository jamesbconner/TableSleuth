"""Compares schemas, and follows them through a table's history."""

from datetime import UTC, datetime

import pytest

from tablesleuth.services.inspection.schemas import Change, Version, compare, list_columns, trace


def _iceberg(number, name, kind="string", **more):
    return {"id": number, "name": name, "type": kind, "required": False, **more}


def _delta(name, kind="string", nullable=True, **metadata):
    return {"name": name, "type": kind, "nullable": nullable, "metadata": metadata}


ADDRESS = {"type": "struct", "fields": [_iceberg(4, "city"), _iceberg(5, "zip", "int")]}


def _changes(old, new):
    return compare(list_columns(old), list_columns(new))


def test_columns_inside_others_have_a_path():
    points = {
        "type": "map",
        "key-id": 7,
        "key": "string",
        "value-id": 8,
        "value": {"type": "list", "element-id": 9, "element": ADDRESS, "element-required": False},
        "value-required": False,
    }
    columns = list_columns(
        [_iceberg(1, "id", "long", required=True), _iceberg(2, "points", points)]
    )
    assert [(each.path, each.type, each.required) for each in columns] == [
        ("id", "long", True),
        ("points", "map<string, list<struct>>", False),
        ("points.value.element.city", "string", False),
        ("points.value.element.zip", "int", False),
    ]


def test_delta_describes_the_same_in_its_own_words():
    inner = {"type": "struct", "fields": [_delta("city", comment="Town")]}
    kind = {
        "type": "map",
        "keyType": "string",
        "valueType": {"type": "array", "elementType": inner},
    }
    first, city = list_columns(
        [
            _delta("points", kind, nullable=False, CURRENT_DEFAULT="x"),
        ]
    )
    assert (first.type, first.required, first.default) == (
        "map<string, array<struct>>",
        True,
        "x",
    )
    assert (city.path, city.required, city.comment) == ("points.value.element.city", False, "Town")


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        ([_iceberg(1, "a"), _iceberg(2, "b")], []),
        ([_iceberg(1, "z"), _iceberg(2, "b")], [Change("renamed", "z", "a", "z")]),
        (
            [_iceberg(2, "b"), _iceberg(3, "a")],
            [Change("added", "a", after="string"), Change("dropped", "a", before="string")],
        ),
        ([_iceberg(1, "a", "long"), _iceberg(2, "b")], [Change("type", "a", "string", "long")]),
        ([_iceberg(1, "a", required=True), _iceberg(2, "b")], [Change("required", "a")]),
        ([_iceberg(1, "a", doc="x"), _iceberg(2, "b")], [Change("comment", "a", None, "x")]),
        (
            [_iceberg(1, "a", **{"write-default": 0}), _iceberg(2, "b")],
            [Change("default", "a", None, "0")],
        ),
        ([_iceberg(2, "b"), _iceberg(1, "a")], [Change("reordered", None)]),
    ],
)
def test_changes_of_a_column(new, expected):
    assert _changes([_iceberg(1, "a"), _iceberg(2, "b")], new) == expected


def test_a_column_with_others_inside_counts_once():
    plain, nested = [_iceberg(1, "id")], [_iceberg(1, "id"), _iceberg(2, "address", ADDRESS)]
    assert _changes(plain, nested) == [Change("added", "address", after="struct")]
    assert _changes(nested, plain) == [Change("dropped", "address", before="struct")]


def test_only_the_column_that_was_renamed_counts():
    old, new = [_iceberg(2, "address", ADDRESS)], [_iceberg(2, "place", ADDRESS)]
    assert _changes(old, new) == [Change("renamed", "place", "address", "place")]


def test_without_ids_a_rename_is_a_drop_and_an_add():
    ids = {"delta.columnMapping.id": 1}
    dropped = [Change("added", "b", after="string"), Change("dropped", "a", before="string")]
    assert _changes([_delta("a")], [_delta("b")]) == dropped
    assert _changes([_delta("a", **ids)], [_delta("b", **ids)]) == [
        Change("renamed", "b", "a", "b")
    ]
    # Column mapping was turned on in between.
    assert _changes([_delta("a")], [_delta("a", **ids)]) == []


A, B = [_iceberg(1, "a")], [_iceberg(1, "b")]


def _steps(numbers, latest=None, first=True):
    versions = [
        Version(str(place), datetime(2026, 1, 1, tzinfo=UTC), number, first and place == 0)
        for place, number in enumerate(numbers)
    ]
    return [(each.when, each.snapshot_id) for each in trace(versions, {0: A, 1: B}, latest)]


@pytest.mark.parametrize(
    ("numbers", "latest", "expected"),
    [
        ([], None, []),
        ([0, 0, 1, 0], 0, [("first", "0"), ("in", "2"), ("in", "3")]),
        ([0], 1, [("first", "0"), ("after", "0")]),
        ([0, None, 1], None, [("first", "0"), ("by", "2")]),
        ([0, None, 0], None, [("first", "0")]),
        ([None, 0], None, [("oldest", "1")]),
        # The change can be in the version that says nothing, or after it.
        ([0, None], 1, [("first", "0"), ("after", "0")]),
        ([None], 1, [("oldest", None)]),
        ([], 1, [("first", None)]),
    ],
)
def test_steps_say_only_what_is_known(numbers, latest, expected):
    assert _steps(numbers, latest) == expected


def test_a_history_that_was_cut_off_has_no_first_version():
    assert _steps([0], first=False) == [("oldest", "0")]
