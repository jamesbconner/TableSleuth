"""Describes what is in a column.

One scan collects what can be collected together. The spread needs the limits from that scan, and
the most common values are counted for one column at a time, because that needs the most memory.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import duckdb

from tablesleuth.schemas.profiles import Bin, ColumnProfile, ValueCount
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import Scan, quote_name, shorten

BINS: Final = 20
TOP: Final = 10
# With more different values, counting each one runs out of memory at the default limit sooner or
# later. DuckDB also has an estimate of the most common values, but it named wrong ones.
COUNTED: Final = 1_000_000

_WHOLE: Final = re.compile(r"U?(TINY|SMALL|BIG|HUGE)INT|U?INTEGER")
_NUMBER: Final = re.compile(rf"{_WHOLE.pattern}|FLOAT|DOUBLE|DECIMAL\(\d+,\d+\)")
_TIME: Final = re.compile(r"DATE|TIMESTAMP(_S|_MS|_NS| WITH TIME ZONE| WITHOUT TIME ZONE)?")
_OTHER: Final = re.compile(
    r"VARCHAR|BOOLEAN|UUID|BLOB|TIME( WITH TIME ZONE)?|ENUM\(.*\)", re.DOTALL
)
_DAY: Final = 86_400.0

# Told how many steps are done, of how many.
Report = Callable[[int, int], None]


@dataclass(frozen=True)
class _Column:
    name: str
    type: str

    @property
    def sql(self) -> str:
        return quote_name(self.name)

    @property
    def is_number(self) -> bool:
        return _NUMBER.fullmatch(self.type) is not None

    @property
    def has_range(self) -> bool:
        return self.is_number or _TIME.fullmatch(self.type) is not None

    @property
    def is_simple(self) -> bool:
        return self.has_range or _OTHER.fullmatch(self.type) is not None

    @property
    def step(self) -> float:
        """The smallest difference between two values, or 0 if there is none."""
        if self.type == "DATE":
            return _DAY
        return 1.0 if _WHOLE.fullmatch(self.type) else 0.0

    @property
    def as_number(self) -> str:
        return f"CAST({self.sql} AS DOUBLE)" if self.is_number else f"epoch({self.sql})"

    @property
    def only_finite(self) -> str:
        can_be_infinite = self.has_range and not (self.step == 1 or self.type[0:3] == "DEC")
        return f"FILTER (isfinite({self.sql}))" if can_be_infinite else ""


def _facts_about(column: _Column) -> str:
    """Return the SQL for everything that one scan can say about a column."""
    name, finite = column.sql, column.only_finite
    facts = {"filled": f"count({name})"}
    if column.is_simple:
        facts |= {
            "distinct_about": f"approx_count_distinct({name})",
            "smallest": shorten(f"min({name}) {finite}"),
            "largest": shorten(f"max({name}) {finite}"),
        }
    if column.has_range:
        facts |= {
            "finite": f"count({name}) {finite}",
            "low": f"min({column.as_number}) {finite}",
            "high": f"max({column.as_number}) {finite}",
            "quartiles": f"CAST(approx_quantile({name}, [0.25, 0.5, 0.75]) {finite} AS VARCHAR[])",
        }
    if column.is_number:
        facts |= {
            "average": f"avg({column.as_number}) {finite}",
            "deviation": f"stddev_samp({column.as_number}) {finite}",
        }
    if column.type == "VARCHAR":
        facts |= {
            "shortest": f"min(length({name}))",
            "longest": f"max(length({name}))",
            "empty": f"count(*) FILTER ({name} = '')",
        }
    return f"struct_pack({', '.join(f'{key} := {value}' for key, value in facts.items())})"


@dataclass(frozen=True)
class _Ranges:
    """How a column's range is split into parts of the same width."""

    column: _Column
    low: float
    width: float
    count: int

    @property
    def sql(self) -> str:
        """The SQL that counts the values in each part."""
        # Rounding can put the largest value just behind the end.
        part = (
            f"floor(({self.column.as_number} - '{self.low!r}'::DOUBLE) / '{self.width!r}'::DOUBLE)"
        )
        inside = f"CAST(least(greatest({part}, 0), {self.count - 1}) AS INTEGER)"
        # Without it, the empty ones would be in the first part, because "greatest" ignores them.
        only = self.column.only_finite or f"FILTER ({self.column.sql} IS NOT NULL)"
        return f"histogram({inside}) {only}"

    def _label(self, value: float) -> str:
        if not self.column.is_number:
            moment = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=value)
            return f"{moment:%Y-%m-%d}" if self.column.step else f"{moment:%Y-%m-%d %H:%M:%S}"
        return str(int(value)) if self.column.step else f"{value:.6g}"

    def bins(self, counts: dict[int, int]) -> list[Bin] | None:
        """Return the parts with their labels, or nothing for years that Python doesn't know."""
        try:
            return [
                Bin(
                    first=self._label(self.low + index * self.width),
                    last=self._label(self.low + (index + 1) * self.width - self.column.step),
                    count=counts.get(index, 0),
                )
                for index in range(self.count)
            ]
        except OverflowError:
            return None


def _split(column: _Column, low: float | None, high: float | None) -> _Ranges | None:
    """Split a column's range, unless it has none or it is too wide to calculate with."""
    if low is None or high is None or not low < high or not math.isfinite(high - low):
        return None
    if not column.step:
        return _Ranges(column, low, (high - low) / BINS, BINS)
    # Whole numbers and days: each part has the same number of them, or some would look emptier.
    values = round((high - low) / column.step) + 1
    together = math.ceil(values / BINS)
    return _Ranges(column, low, together * column.step, math.ceil(values / together))


class _Reader:
    """Runs the queries for one table or file."""

    def __init__(self, connection: duckdb.DuckDBPyConnection, scan: Scan) -> None:
        self._connection = connection
        self._scan = scan

    def _rows(self, what: str, then: str = "") -> list[tuple[Any, ...]]:
        # The function is one of the texts in queries/scans.py, and names are quoted.
        query = f"SELECT {what} FROM {self._scan.function} {then}"  # nosec B608
        return self._connection.execute(query, self._scan.arguments).fetchall()

    def columns(self, wanted: Sequence[str]) -> list[_Column]:
        described = self._connection.execute(
            f"DESCRIBE SELECT * FROM {self._scan.function}",  # nosec B608
            self._scan.arguments,
        ).fetchall()
        types = {str(name): str(kind) for name, kind, *_ in described}
        for name in wanted:
            if name not in types:
                raise ConnectionFailedError(f"There is no column {name} here")
        return [_Column(name, types[name]) for name in dict.fromkeys(wanted)]

    def facts(self, columns: Sequence[_Column]) -> tuple[int, list[dict[str, Any]]]:
        [row] = self._rows(", ".join(["count(*)", *map(_facts_about, columns)]))
        return row[0], list(row[1:])

    def spread(
        self, columns: Sequence[_Column], facts: Sequence[dict[str, Any]]
    ) -> dict[str, list[Bin] | None]:
        split = [
            _split(column, found.get("low"), found.get("high"))
            for column, found in zip(columns, facts, strict=True)
        ]
        ranges = [each for each in split if each is not None]
        if not ranges:
            return {}
        [row] = self._rows(", ".join(each.sql for each in ranges))
        return {
            each.column.name: each.bins(counts) for each, counts in zip(ranges, row, strict=True)
        }

    def top(self, column: _Column, about: int) -> tuple[int, list[ValueCount]] | None:
        """Return how many different values there are and the most common, if they fit in memory."""
        if about > COUNTED:
            return None
        name = column.sql
        try:
            rows = self._rows(
                f"{shorten(name)}, count(*), count(*) OVER ()",
                f"WHERE {name} IS NOT NULL GROUP BY {name} ORDER BY 2 DESC, {name} LIMIT {TOP}",
            )
        except duckdb.OutOfMemoryException:
            return None
        found = [ValueCount(value=value, count=count) for value, count, _ in rows]
        return (rows[0][2] if rows else 0), found


def _finite(value: float | None) -> float | None:
    """Return a number that JSON can hold. Adding up very large ones can end in infinity."""
    return value if value is not None and math.isfinite(value) else None


def read_profiles(
    connection: duckdb.DuckDBPyConnection, scan: Scan, wanted: Sequence[str], report: Report
) -> list[ColumnProfile]:
    """Describe some columns.

    Args:
        connection: Can read the table or file.
        scan: How to read it.
        wanted: The names of the columns.
        report: Called after each step.

    Raises:
        ConnectionFailedError: There is no such column.
    """
    reader = _Reader(connection, scan)
    columns = reader.columns(wanted)
    steps = len(columns) + 2
    report(0, steps)
    rows, facts = reader.facts(columns)
    report(1, steps)
    spread = reader.spread(columns, facts)
    profiles = []
    for done, (column, found) in enumerate(zip(columns, facts, strict=True), start=2):
        report(done, steps)
        filled, about = found["filled"], found.get("distinct_about")
        counted = reader.top(column, about) if about is not None else None
        profiles.append(
            ColumnProfile(
                name=column.name,
                type=column.type,
                rows=rows,
                nulls=rows - filled,
                # An estimate can be more than there are.
                distinct=counted[0] if counted else None if about is None else min(about, filled),
                distinct_is_exact=counted is not None,
                smallest=found.get("smallest"),
                largest=found.get("largest"),
                not_finite=filled - found["finite"] if "finite" in found else 0,
                average=_finite(found.get("average")),
                deviation=_finite(found.get("deviation")),
                quartiles=found.get("quartiles"),
                shortest=found.get("shortest"),
                longest=found.get("longest"),
                empty=found.get("empty"),
                bins=spread.get(column.name),
                top=counted[1] if counted else None,
                read_at=datetime.now(UTC),
            )
        )
    return profiles
