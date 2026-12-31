"""Measures whether one version of a table is faster to read than another."""

from tablesleuth.services.speed.kinds import KINDS
from tablesleuth.services.speed.measure import RUNS
from tablesleuth.services.speed.steps import (
    WrongQueryError,
    columns_of,
    list_tests,
    run_test,
    start,
)

__all__ = ["KINDS", "RUNS", "WrongQueryError", "columns_of", "list_tests", "run_test", "start"]
