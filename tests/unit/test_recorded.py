"""Checks what is read from the records of a snapshot's writer."""

import pytest

from tablesleuth.db import Snapshot
from tablesleuth.services.inspection import recorded_by_writer

POSITIONS = {"total-position-deletes": "30", "total-equality-deletes": "0"}


@pytest.mark.parametrize(
    ("stored", "left", "summary", "deleted"),
    [
        (100, 90, {}, 10),
        (100, 0, {}, 100),
        (100, None, POSITIONS, 30),
        # More deletes than rows, because some name the same one.
        (20, None, POSITIONS, 20),
        (100, None, POSITIONS | {"total-equality-deletes": "1"}, None),
        (100, None, {"total-position-deletes": "30"}, None),
        (100, None, {"total-equality-deletes": "0"}, None),
        (100, None, POSITIONS | {"total-position-deletes": "-1"}, None),
        # Python refuses to read a number as long as this one.
        (100, None, POSITIONS | {"total-position-deletes": "9" * 5000}, None),
        (None, None, POSITIONS, None),
    ],
)
def test_deleted_rows_are_never_guessed(stored, left, summary, deleted):
    assert Snapshot(stored_rows=stored, rows=left, summary=summary).deleted_rows == deleted


def test_metrics_of_delta_are_put_next_to_the_rest():
    summary = {
        "operation": "DELETE",
        "timestamp": 1,
        "engineInfo": "Apache-Spark/4.1.4 Delta-Lake/4.5.0",
        "readVersion": 2,
        "isBlindAppend": False,
        "zOrderBy": ["id"],
        "operationMetrics": {"numDeletedRows": "20", "nothing": None},
    }
    writer, recorded = recorded_by_writer(summary)
    assert writer == "Apache-Spark/4.1.4 Delta-Lake/4.5.0"
    assert recorded == {
        "isBlindAppend": "false",
        "numDeletedRows": "20",
        "readVersion": "2",
        "zOrderBy": '["id"]',
    }


@pytest.mark.parametrize(
    ("summary", "writer"),
    [
        ({"clientVersion": "delta-rs.1.7.0"}, "delta-rs.1.7.0"),
        ({"engine-name": "spark", "engine-version": "4.1.4"}, "spark 4.1.4"),
        ({"trino_query_id": "1"}, "Trino or Athena"),
        ({"operationMetrics": "broken"}, None),
    ],
)
def test_the_engine_goes_by_several_names(summary, writer):
    assert recorded_by_writer(summary)[0] == writer


def test_the_engine_is_not_said_twice():
    summary = {"engine-name": "spark", "engine-version": "4.1.4", "app-name": "nightly"}
    assert recorded_by_writer(summary) == ("spark 4.1.4", {"app-name": "nightly"})
