"""The kinds of query that a speed test can run.

To add one, add it to ``KINDS``. The page and the API find it there.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from tablesleuth.services.queries import NUMBER

# What the version that is tested is called in a query of the user's own.
OWN_NAME: Final = "this_table"


@dataclass(frozen=True)
class Kind:
    """A query, and how the page describes it."""

    name: str
    label: str
    description: str
    # What the first number of its result counts.
    answer: str
    # Gets the function that reads a version, the column and its type. Returns two numbers first: a
    # count, and one that is the same for the same result in any order. A condition is added at
    # {where}. None when the user writes the query.
    query: Callable[[str, str, str], str] | None
    has_condition: bool = False

    @property
    def has_sql(self) -> bool:
        """Whether the user writes the query."""
        return self.query is None


def _range(source: str, column: str, of_type: str) -> str:
    # The average of fractions depends on the order of the rows, so it can't tell results apart.
    average = f", avg({column})" if NUMBER.fullmatch(of_type) else ""
    return (
        f"SELECT count({column}), hash(min({column}), max({column})){average} "  # nosec B608
        f"FROM {source}"
    )


# Hashes make DuckDB read the values. It answers a simple count without opening the files.
KINDS: Final = {
    kind.name: kind
    for kind in (
        Kind(
            "read_column",
            "Read a column",
            "Reads one column of every row, as a report over the whole table does.",
            "Rows",
            lambda source, column, _: f"SELECT count(*), sum(hash({column})) FROM {source}",  # nosec B608
        ),
        Kind(
            "find_rows",
            "Find rows",
            "Reads all columns of the rows that match a condition.",
            "Rows found",
            lambda source, *_: f"SELECT count(*), sum(hash(found)) FROM {source} found {{where}}",  # nosec B608
            has_condition=True,
        ),
        Kind(
            "group",
            "Group by a column",
            "Counts the rows for each value of a column.",
            "Groups",
            lambda source, column, _: (
                "SELECT count(*), sum(hash(value, many)) FROM "  # nosec B608
                f"(SELECT {column} AS value, count(*) AS many FROM {source} GROUP BY 1)"
            ),
        ),
        Kind(
            "distinct",
            "Count different values",
            "Counts how many different values a column has, without nulls.",
            "Different values",
            lambda source, column, _: (
                "SELECT count(value), sum(hash(value)) FROM "  # nosec B608
                f"(SELECT DISTINCT {column} AS value FROM {source})"
            ),
        ),
        Kind(
            "range",
            "Smallest, largest and average",
            "Finds the smallest and the largest value of a column, and the average of numbers.",
            "Values",
            _range,
        ),
        Kind(
            "own",
            "Your own query",
            f"Runs your SELECT. In it, {OWN_NAME} stands for the version that is tested.",
            "Rows in the result",
            None,
        ),
    )
}
