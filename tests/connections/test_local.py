"""Tests for the check of the local folders."""

import pytest

from tablesleuth.services.connections import check_local, local
from tablesleuth.services.storage import LocationRules


@pytest.fixture
def use(monkeypatch):
    """Set the local folders."""

    def use(*folders):
        rules = LocationRules.parse(";".join(f"D:/lake={folder}" for folder in folders))
        monkeypatch.setattr(local, "rules", lambda: rules)

    return use


async def test_a_folder_counts_when_there_is_something_in_it(use, tmp_path):
    use()
    assert (await check_local()).state == "not_set_up"
    used, unused = tmp_path / "used", tmp_path / "unused"
    used.mkdir()
    unused.mkdir()
    # Git needs a file in the folder that comes with TableSleuth.
    (unused / ".gitignore").touch()
    use(unused)
    assert (await check_local()).state == "not_set_up"
    (used / "orders").mkdir()
    use(unused, used)
    assert (await check_local()).model_dump() == {"state": "ok", "error": None}


async def test_a_folder_that_is_not_there_is_named_by_its_settings(use, tmp_path):
    (tmp_path / "orders").mkdir()
    use(tmp_path, tmp_path / "gone")
    status = await check_local()
    assert (status.state, status.error) == ("failed", local.MISSING)
    assert str(tmp_path) not in status.error


async def test_a_folder_that_cannot_be_read(use, tmp_path):
    (tmp_path / "file").touch()
    use(tmp_path / "file")
    assert (await check_local()).error == local.UNREADABLE
