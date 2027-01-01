"""Checks how the setting for deleted files is understood. ``tests/db`` has whole tables."""

from datetime import timedelta

import pytest

from tablesleuth.services.unused import NotCertainError
from tablesleuth.services.unused.delta import waiting_time

NAME = "delta.deletedFileRetentionDuration"


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ("interval 30 days", timedelta(days=30)),
        ("INTERVAL 2 Weeks", timedelta(days=14)),
        ("240 hours", timedelta(days=10)),
        ("interval 1 week 2 days", timedelta(days=9)),
        # A write can still be going on, whatever the table says.
        ("interval 0 hours", timedelta(days=3)),
        ("interval 999999999999 weeks", timedelta.max),
    ],
)
def test_settings(setting, expected):
    assert waiting_time({NAME: setting}) == expected


def test_without_a_setting():
    assert waiting_time({}) == timedelta(days=7)


@pytest.mark.parametrize("setting", ["", "interval", "interval 1 month", "soon", "interval -1 day"])
def test_settings_that_are_not_understood(setting):
    with pytest.raises(NotCertainError, match="can't be understood"):
        waiting_time({NAME: setting})
