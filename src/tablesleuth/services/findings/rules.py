"""Runs every rule on a table."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from tablesleuth.services.findings import files
from tablesleuth.services.findings.facts import NotKnownError, Problem, TableFacts
from tablesleuth.services.findings.limits import Limits

type Rule = Callable[[TableFacts, Limits], Problem | None]

# By the name that is stored, which must not change. Each with its title.
RULES: Final[dict[str, tuple[str, Rule]]] = {
    "small_files": ("Small files", files.small_files),
    "small_partitions": ("Partitions too small", files.small_partitions),
    "uneven_partitions": ("Uneven partitions", files.uneven_partitions),
    "deleted_rows": ("Deleted rows build up", files.deleted_rows),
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
            {"title": RULES[name][0], "reason": reason} for name, reason in self.unchecked.items()
        ]


def judge(facts: TableFacts, limits: Limits) -> Verdict:
    """Run every rule. One that lacks a number is left out, and never guesses."""
    verdict = Verdict([], [], {})
    for name, (_, rule) in RULES.items():
        try:
            problem = rule(facts, limits)
        except NotKnownError as exc:
            verdict.unchecked[name] = str(exc)
            continue
        verdict.checked.append(name)
        if problem is not None:
            verdict.problems.append((name, problem))
    return verdict
