"""The rule about columns that no search can skip files for."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from tablesleuth.services.findings import IcebergFacts, Limits, TableFacts, judge
from tablesleuth.services.findings.columns import without_limits
from tablesleuth.services.inspection.column_searches import ColumnSearch, ColumnSearches


def _column(path, *, files=20.0, lacking=20):
    return ColumnSearch(None, path, None, files, files / 20, lacking)


KNOWN = _column("id", files=2.0, lacking=0)


def _facts(*columns, files=20, left_out=0, table_format="iceberg", **properties):
    return TableFacts(
        format=table_format,
        files=None,
        partitioned=False,
        searches=ColumnSearches(files, left_out, list(columns)),
        properties={name.replace("__", "."): value for name, value in properties.items()},
    )


def _find(*columns, **others):
    problem = without_limits(_facts(*columns, **others), Limits())
    return problem and (problem.level, problem.evidence[-1].value)


def test_columns_that_no_file_has_limits_for():
    assert _find(KNOWN, _column("note"), _column("address.city")) == ("low", "note, address.city")
    assert _find(_column("note"), _column("city")) == ("medium", "note, city")
    many = [_column(f"c{number}") for number in range(13)]
    assert _find(KNOWN, *many)[1].endswith("c8, c9 and 3 more")


def test_columns_that_are_no_problem():
    assert _find(KNOWN) is None
    # Half of the files are older than the column.
    assert _find(KNOWN, _column("new", files=11.0, lacking=10)) is None
    # Its limits follow from the partition, it only has nulls, or its type can't be searched.
    assert _find(KNOWN, _column("day", files=3.0, lacking=0)) is None
    assert _find(KNOWN, _column("empty", files=0.0, lacking=0)) is None
    assert _find(KNOWN, ColumnSearch(None, "tags", None, None, None, None)) is None
    # Delta never has limits for a flag.
    assert _find(KNOWN, ColumnSearch(None, "flag", None, 20.0, 1.0, None)) is None
    assert _find(_column("note"), files=9) is None


def test_columns_that_shall_have_no_limits():
    chosen = {"write__metadata__metrics__column__note": "none"}
    assert _find(KNOWN, _column("note"), **chosen) is None
    assert _find(KNOWN, _column("note"), _column("city"), **chosen) == ("low", "city")
    full = {"write__metadata__metrics__column__note": "full"}
    assert _find(KNOWN, _column("note"), **full) == ("low", "note")
    listed = {"table_format": "delta", "delta__dataSkippingStatsColumns": "id"}
    assert _find(KNOWN, _column("note"), **listed) is None


@pytest.mark.parametrize(
    ("table_format", "setting"),
    [
        ("iceberg", "write.metadata.metrics.column.<name>"),
        ("delta", "delta.dataSkippingStatsColumns"),
    ],
)
def test_the_advice_fits_the_format(table_format, setting):
    problem = without_limits(_facts(KNOWN, _column("note"), table_format=table_format), Limits())
    assert setting in problem.advice


def test_what_was_not_looked_at_is_not_judged():
    own = IcebergFacts(datetime.now(UTC), None, [], [], [])
    unread = replace(_facts(), searches=None, iceberg=own)
    assert "could not be read" in judge(unread, Limits()).unchecked["without_limits"]
    partly = replace(_facts(KNOWN, left_out=3), iceberg=own)
    assert "too many files" in judge(partly, Limits()).unchecked["without_limits"]
    # One that was found is still worth saying.
    assert _find(KNOWN, _column("note"), left_out=3) == ("low", "note")
