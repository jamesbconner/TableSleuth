"""Finds out what is wrong with a table, and keeps track of it."""

from tablesleuth.services.findings.athena import athena_commands
from tablesleuth.services.findings.changes import count_changes, list_changes
from tablesleuth.services.findings.dashboard import get_dashboard
from tablesleuth.services.findings.facts import (
    DeltaFacts,
    IcebergFacts,
    Layout,
    Manifest,
    TableFacts,
    Unused,
    commands_for,
)
from tablesleuth.services.findings.iceberg import find_expired
from tablesleuth.services.findings.limit_settings import (
    KINDS,
    LimitError,
    load_limits,
    save_limits,
    values_of,
)
from tablesleuth.services.findings.limits import Limits
from tablesleuth.services.findings.ranges import covered
from tablesleuth.services.findings.rules import RULES, Verdict, judge
from tablesleuth.services.findings.store import (
    dismiss,
    last_check,
    list_findings,
    restore,
    save_verdict,
)

__all__ = [
    "KINDS",
    "RULES",
    "DeltaFacts",
    "IcebergFacts",
    "Layout",
    "LimitError",
    "Limits",
    "Manifest",
    "TableFacts",
    "Unused",
    "Verdict",
    "athena_commands",
    "commands_for",
    "count_changes",
    "covered",
    "dismiss",
    "find_expired",
    "get_dashboard",
    "judge",
    "last_check",
    "list_changes",
    "list_findings",
    "load_limits",
    "restore",
    "save_limits",
    "save_verdict",
    "values_of",
]
