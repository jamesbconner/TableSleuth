"""The kinds of query that a speed test can run.

To add one, add it to ``KINDS``. The page and the API find it there.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class Kind:
    """A query, and how the page describes it."""

    name: str
    label: str
    description: str
    # What the first number of its result counts.
    answer: str
    # Gets the function that reads a version, and the column. Returns two numbers: a count, and a
    # sum that is the same for the same result in any order. A condition is added at {where}.
    query: Callable[[str, str], str]
    has_condition: bool = False


# Hashes make DuckDB read the values. It answers a simple count without opening the files.
KINDS: Final = {
    kind.name: kind
    for kind in (
        Kind(
            "read_column",
            "Read a column",
            "Reads one column of every row, as a report over the whole table does.",
            "Rows",
            lambda source, column: f"SELECT count(*), sum(hash({column})) FROM {source}",  # nosec B608
        ),
        Kind(
            "find_rows",
            "Find rows",
            "Reads all columns of the rows that match a condition.",
            "Rows found",
            lambda source, _: f"SELECT count(*), sum(hash(found)) FROM {source} found {{where}}",  # nosec B608
            has_condition=True,
        ),
        Kind(
            "group",
            "Group by a column",
            "Counts the rows for each value of a column.",
            "Groups",
            lambda source, column: (
                "SELECT count(*), sum(hash(value, many)) FROM "  # nosec B608
                f"(SELECT {column} AS value, count(*) AS many FROM {source} GROUP BY 1)"
            ),
        ),
    )
}
