"""Tests which Delta versions count as readable, from the names in the log folder."""

import pytest
from pyarrow.fs import LocalFileSystem

from tablesleuth.services.tables.delta_log import read_commit, read_log


def _v(*versions):
    return [f"{version:020}.json" for version in versions]


UUID = "80a083e8-7026-4e79-81be-64bd76c43a11"


@pytest.mark.parametrize(
    ("names", "readable"),
    [
        (_v(0, 1, 2), {0, 1, 2}),
        (_v(1, 2), set()),
        (_v(0, 2), {0}),
        ([*_v(3, 4, 5), f"{4:020}.checkpoint.parquet"], {4, 5}),
        ([*_v(5), f"{4:020}.checkpoint.parquet"], {4, 5}),
        ([*_v(4, 5), f"{4:020}.checkpoint.{UUID}.json"], {4, 5}),
        ([*_v(4, 5), f"{4:020}.checkpoint.{UUID}.parquet"], {4, 5}),
        ([*_v(4), *(f"{4:020}.checkpoint.{n:010}.{2:010}.parquet" for n in (1, 2))], {4}),
        # Half of a checkpoint is none.
        ([*_v(4), f"{4:020}.checkpoint.{1:010}.{2:010}.parquet"], set()),
        # Files that are not commits.
        ([*_v(1), f"{0:020}.crc", "_last_checkpoint", f"{0:020}.{1:020}.compacted.json"], set()),
        # Later than what was opened.
        (_v(0, 1, 6), {0, 1}),
    ],
)
def test_which_versions_can_be_read(tmp_path, names, readable):
    (tmp_path / "_delta_log").mkdir()
    for name in names:
        (tmp_path / "_delta_log" / name).touch()
    assert read_log(LocalFileSystem(), tmp_path.as_posix(), 5).readable == readable


def test_what_a_commit_says_about_itself(tmp_path):
    (tmp_path / "_delta_log").mkdir()
    lines = ['{"add":{"path":"commitInfo"}}', '{"commitInfo":{"operation":"WRITE"}}']
    for version, content in enumerate(("\n".join(lines), lines[0], "")):
        (tmp_path / "_delta_log" / f"{version:020}.json").write_text(content)
    log = read_log(LocalFileSystem(), tmp_path.as_posix(), 5)
    assert [read_commit(log, version) for version in range(3)] == [{"operation": "WRITE"}, {}, {}]
