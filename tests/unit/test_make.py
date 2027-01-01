"""Tests for the development commands that could lose something."""

import importlib.util
import zipfile
from pathlib import Path

import click
import pytest

_SPEC = importlib.util.spec_from_file_location("make", Path(__file__).parents[2] / "make.py")
make = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(make)


def test_two_backups_in_one_second_are_both_kept(tmp_path):
    # Restoring makes one too. It once replaced the very backup that was about to be restored.
    names = []
    for _ in range(3):
        file = make._new_file(tmp_path, "tablesleuth-2026-12-31-180953")
        file.touch()
        names.append(file.name)
    assert names == [
        "tablesleuth-2026-12-31-180953.dump",
        "tablesleuth-2026-12-31-180953-2.dump",
        "tablesleuth-2026-12-31-180953-3.dump",
    ]


def test_the_database_is_taken_out_of_a_download(tmp_path):
    file = tmp_path / "download.zip"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("../settings.env", "x")
        archive.writestr("database.dump", b"the data")
    with make._dump_in(file) as dump:
        assert dump.read_bytes() == b"the data"
    assert not dump.exists()
    assert list(tmp_path.iterdir()) == [file]

    plain = tmp_path / "plain.dump"
    plain.write_bytes(b"PGDMP")
    with make._dump_in(plain) as dump:
        assert dump == plain


def test_another_zip_file_is_refused(tmp_path):
    file = tmp_path / "photos.zip"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("photo", "x")
    with pytest.raises(click.ClickException, match="no backup in it"), make._dump_in(file):
        pass
