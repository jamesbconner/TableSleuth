"""Finds out what is wrong with a table, and keeps track of it."""

from tablesleuth.services.findings.facts import (
    DeltaFacts,
    IcebergFacts,
    Layout,
    TableFacts,
    Unused,
    commands_for,
)
from tablesleuth.services.findings.limits import Limits
from tablesleuth.services.findings.rules import Verdict, judge
from tablesleuth.services.findings.store import (
    dismiss,
    last_check,
    list_findings,
    restore,
    save_verdict,
)

__all__ = [
    "DeltaFacts",
    "IcebergFacts",
    "Layout",
    "Limits",
    "TableFacts",
    "Unused",
    "Verdict",
    "commands_for",
    "dismiss",
    "judge",
    "last_check",
    "list_findings",
    "restore",
    "save_verdict",
]
