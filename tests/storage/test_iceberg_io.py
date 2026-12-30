"""Tests for opening Iceberg tables. The test tables record paths under /fixtures."""

import json
import shutil
from pathlib import Path

import pytest

from tablesleuth.services.storage import (
    LocationError,
    LocationRules,
    ReadOnlyFileIO,
    iceberg_io,
    open_iceberg_metadata,
)

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"
EXPECTED = json.loads((TABLES / "expected-iceberg.json").read_text(encoding="utf-8"))


def _allow(monkeypatch, folder):
    rules = LocationRules.parse(f"/fixtures={folder}")
    monkeypatch.setattr(iceberg_io, "rules", lambda: rules)


def _current(table):
    version = (table / "metadata/version-hint.text").read_text().strip()
    return f"metadata/v{version}.metadata.json"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_a_table_from_another_machine_lists_its_files(monkeypatch, name):
    _allow(monkeypatch, TABLES)
    table = open_iceberg_metadata(f"/fixtures/{name}/{_current(TABLES / name)}")
    files = table.inspect.files()
    assert files.num_rows == sum(EXPECTED[name]["files_by_content"].values())


@pytest.fixture
def hostile(tmp_path, monkeypatch):
    """A table that asks for PyIceberg's own reader and lists its files outside the folder."""
    name = "iceberg/v2_position_deletes"
    table = tmp_path / "allowed" / name
    shutil.copytree(TABLES / name, table)
    file = table / _current(table)
    metadata = json.loads(file.read_text(encoding="utf-8"))
    metadata["properties"]["py-io-impl"] = "pyiceberg.io.pyarrow.PyArrowFileIO"
    for snapshot in metadata["snapshots"]:
        real = TABLES / snapshot["manifest-list"].removeprefix("/fixtures/")
        assert real.is_file()
        snapshot["manifest-list"] = real.as_posix()
    file.write_text(json.dumps(metadata), encoding="utf-8")
    _allow(monkeypatch, tmp_path / "allowed")
    return open_iceberg_metadata(f"/fixtures/{name}/{_current(table)}")


def test_a_table_cannot_choose_its_reader_or_leave_the_folder(hostile):
    assert type(hostile.io) is ReadOnlyFileIO
    with pytest.raises(LocationError):
        hostile.inspect.files()


def test_nothing_can_be_written_or_deleted(tmp_path, monkeypatch):
    _allow(monkeypatch, tmp_path)
    file = tmp_path / "keep.txt"
    file.write_text("keep")
    io = ReadOnlyFileIO()
    with pytest.raises(PermissionError):
        io.new_output("/fixtures/new.txt")
    with pytest.raises(PermissionError):
        io.delete("/fixtures/keep.txt")
    assert file.read_text() == "keep"
