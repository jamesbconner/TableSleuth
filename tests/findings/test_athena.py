"""Commands for Athena, and the findings that have them."""

import pytest

from tablesleuth.schemas.tables import CatalogSource, PathSource
from tablesleuth.services.findings import (
    Limits,
    TableFacts,
    athena_commands,
    commands_for,
    judge,
)
from tablesleuth.services.findings.athena import AthenaCommands
from tablesleuth.services.inspection.column_searches import ColumnSearches
from tablesleuth.services.inspection.facts import pack
from tablesleuth.services.inspection.file_lists import read_list
from tests.findings.test_iceberg import _line, _metadata
from tests.findings.test_rules import SOURCE, _file

OPTIMIZE = "OPTIMIZE sales.orders REWRITE DATA USING BIN_PACK"


def _commands(source=SOURCE, version="2", *, in_glue=True):
    return athena_commands(source, version, in_glue=in_glue)


def _athena(metadata, files):
    """Return the command for Athena of each finding, and what makes it different."""
    facts = TableFacts(
        format="iceberg",
        files=read_list(pack(files)[1]),
        partitioned=False,
        searches=ColumnSearches(0, 0, []),
        iceberg=metadata,
        commands=commands_for(SOURCE, "iceberg"),
        athena=_commands(),
    )
    problems = judge(facts, Limits()).problems
    assert all(problem.command for _, problem in problems)
    return {name: problem.athena and problem.athena.text for name, problem in problems}


def test_findings_with_a_command_for_athena():
    files = [
        *[_file(1000)] * 20,
        *[_file(10, content="position deletes", rows=900)],
        _file(10, content="equality deletes"),
    ]
    assert _athena(_metadata(_line([30] * 10 + [0])), files) == {
        "small_files": OPTIMIZE,
        "deleted_rows": OPTIMIZE,
        "equality_deletes": OPTIMIZE,
        "old_snapshots": "VACUUM sales.orders",
    }


def test_the_notes_say_what_is_different():
    commands = _commands()
    assert "optimize_rewrite_data_file_threshold" in commands.compact.note
    assert "optimize_rewrite_delete_file_threshold" in commands.compact_deletes.note
    for part in ("vacuum_max_snapshot_age_seconds", "also deletes files", "s3:DeleteObject"):
        assert part in commands.expire.note


@pytest.mark.parametrize("version", ["1", "3", None])
def test_athena_only_works_on_version_2(version):
    assert _commands(version=version) == AthenaCommands()


def test_athena_only_finds_tables_in_glue():
    assert _commands(in_glue=False) == AthenaCommands()
    assert _commands(PathSource(kind="path", path="s3://lake/orders")) == AthenaCommands()


@pytest.mark.parametrize(
    "name", ["_orders", "my-orders", "1orders", "or ders", "a`; DROP TABLE b", "a\n", "Orders"]
)
def test_names_that_aws_does_not_explain(name):
    for changes in ({"table": name}, {"namespace": [name]}):
        source = CatalogSource.model_validate({**SOURCE.model_dump(), **changes})
        assert _commands(source) == AthenaCommands()
