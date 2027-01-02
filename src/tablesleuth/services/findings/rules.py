"""Runs every rule on a table."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from tablesleuth.schemas.tables import TableFormat
from tablesleuth.services.findings import columns, delta, files, iceberg
from tablesleuth.services.findings.facts import BAD_NUMBER, NotKnownError, Problem, TableFacts
from tablesleuth.services.findings.limits import Limits

logger = logging.getLogger(__name__)

type Check = Callable[[TableFacts, Limits], Problem | list[Problem] | None]


@dataclass(frozen=True)
class Rule:
    """One thing to look for."""

    title: str
    check: Check
    # None for both.
    format: TableFormat | None = None


# By the name that is stored, which must not change.
RULES: Final[dict[str, Rule]] = {
    "small_files": Rule("Small files", files.small_files),
    "small_partitions": Rule("Partitions too small", files.small_partitions),
    "uneven_partitions": Rule("Uneven partitions", files.uneven_partitions),
    "deleted_rows": Rule("Deleted rows build up", files.deleted_rows),
    "without_limits": Rule("Columns without smallest and largest value", columns.without_limits),
    "equality_deletes": Rule("Equality deletes", iceberg.equality_deletes, "iceberg"),
    "old_snapshots": Rule("Many old snapshots", iceberg.many_old_snapshots, "iceberg"),
    "many_manifests": Rule("Too many manifests", iceberg.many_manifests, "iceberg"),
    "outdated_statistics": Rule("Outdated statistics", iceberg.outdated_statistics, "iceberg"),
    "aws_maintenance": Rule("Maintenance by AWS", iceberg.aws_maintenance, "iceberg"),
    "unused_files": Rule("Files of old versions", delta.unused_files, "delta"),
    "long_log": Rule("Long log since the last checkpoint", delta.long_log, "delta"),
    "worn_off_order": Rule("Clustering has worn off", delta.worn_off_order, "delta"),
    "costly_changes": Rule("Costly changes", delta.costly_changes, "delta"),
}


@dataclass(frozen=True)
class Verdict:
    """What the rules said about a table."""

    # With the name of its rule.
    problems: list[tuple[str, Problem]]
    # The rules that ran, whether or not they found something.
    checked: list[str]
    # Why the others could not run.
    unchecked: dict[str, str]

    def unchecked_titles(self) -> list[dict[str, str]]:
        """Return the rules that could not run, as they are stored with an inspection."""
        return [
            {"title": RULES[name].title, "reason": reason}
            for name, reason in self.unchecked.items()
        ]


def judge(facts: TableFacts, limits: Limits) -> Verdict:
    """Run every rule for the table's format. One that lacks a number is left out."""
    verdict = Verdict([], [], {})
    for name, rule in RULES.items():
        if rule.format not in (None, facts.format):
            continue
        try:
            found = rule.check(facts, limits)
        except NotKnownError as exc:
            verdict.unchecked[name] = str(exc)
            continue
        except (ArithmeticError, ValueError) as exc:
            # The numbers come from the table, and one that makes no sense must not stop the rest.
            logger.warning("The rule %s failed: %s", name, type(exc).__name__)
            verdict.unchecked[name] = BAD_NUMBER
            continue
        verdict.checked.append(name)
        problems = found if isinstance(found, list) else [found]
        verdict.problems.extend((name, each) for each in problems if each is not None)
    return verdict
