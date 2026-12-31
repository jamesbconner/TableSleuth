"""Tests for the development commands that could lose something."""

import importlib.util
from pathlib import Path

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
