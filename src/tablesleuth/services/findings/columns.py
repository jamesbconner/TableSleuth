"""A rule about the smallest and largest values that the metadata has for each file."""

from typing import TYPE_CHECKING, Final

from tablesleuth.services.findings.facts import Evidence, NotKnownError, Problem, TableFacts
from tablesleuth.services.findings.limits import Limits

if TYPE_CHECKING:
    from tablesleuth.services.inspection.column_searches import ColumnSearch

_NAMES_SHOWN: Final = 10

_ADVICE: Final = {
    "iceberg": (
        "If you search by one of them, set the table's property "
        "write.metadata.metrics.column.<name> to truncate(16), and then write its files again. "
        "Without a setting, Iceberg only keeps them for the first 100 columns."
    ),
    "delta": (
        "If you search by one of them, set the table's property delta.dataSkippingStatsColumns "
        "to the columns that you search by, and then write its files again. Without a setting, "
        "Delta only keeps them for the first 32 columns."
    ),
}


def _is_chosen(facts: TableFacts, column: str) -> bool:
    """Return whether the table's settings say that a column shall have no limits."""
    if facts.format == "delta":
        # A list of those that shall have them.
        return "delta.dataSkippingStatsColumns" in facts.properties
    mode = facts.properties.get(f"write.metadata.metrics.column.{column}", "")
    return mode.lower() in ("none", "counts")


def _opens_all(column: ColumnSearch) -> bool:
    """Return whether no file has limits for a column.

    When a column is newer than some files, only those lack them. That mends itself.
    """
    return bool(column.without_limits) and column.files == column.without_limits


def without_limits(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find columns that no search can skip files for."""
    searches = facts.searches
    if searches is None:
        raise NotKnownError("The list of files could not be read")
    if searches.files < limits.searched_files:
        return None
    # Types without a smallest and largest value have no number here.
    able = [each for each in searches.columns if each.without_limits is not None]
    found = [each.path for each in able if _opens_all(each) and not _is_chosen(facts, each.path)]
    if not found:
        if searches.left_out:
            raise NotKnownError("There are too many files to look at every column")
        return None
    more = len(found) - _NAMES_SHOWN
    names = ", ".join(found[:_NAMES_SHOWN]) + (f" and {more:,} more" if more > 0 else "")
    return Problem(
        level="medium" if len(found) == len(able) else "low",
        evidence=[
            Evidence("Data files", searches.files),
            Evidence("Columns that could have them", len(able)),
            Evidence("Columns without", len(found)),
            Evidence("Their names", names, "text"),
        ],
        limit=(
            f"The table has at least {limits.searched_files} data files, and its metadata has a "
            "column's smallest and largest value for none of them. It is medium when that is so "
            "for every column"
        ),
        why=(
            "Engines use the smallest and largest value of a column in each file to skip files. "
            "Without them, a search by this column has to open every file."
        ),
        advice=_ADVICE[facts.format],
    )
