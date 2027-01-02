"""Says for each column how many files a search for one value has to open.

It goes by what the metadata says about each file, as engines do before they open any.
"""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final, Self

import pyarrow as pa
import pyarrow.compute as pc

from tablesleuth.services.findings import covered

# This many files times columns. It takes up to about 20 seconds.
MOST_VALUES: Final = 3_000_000


@dataclass(frozen=True)
class ColumnFiles:
    """What the metadata says about one column in each data file."""

    id: int | None
    path: str
    # Its size in all files, if the metadata says.
    bytes: int | None = None
    # The smallest and largest value in each file, or null. None when values of its type can't be
    # searched for, or when there are too many columns.
    low: pa.ChunkedArray | None = None
    high: pa.ChunkedArray | None = None
    # Whether a file has no value at all, so that no search has to open it.
    empty: Sequence[bool] = ()
    # The partition of each file, as far as it follows from this column. None where it doesn't.
    parts: Sequence[str | None] | None = None
    # Whether the format keeps limits for this type at all.
    has_limits: bool = True


@dataclass(frozen=True)
class ColumnSearch:
    """What a search for one value of a column has to open."""

    id: int | None
    path: str
    bytes: int | None
    # How many files on average, and which part of the table's size they are.
    files: float | None
    part: float | None
    # Files that every search has to open, because the metadata has no limits for them. None when
    # the format never has limits for this type.
    without_limits: int | None


@dataclass(frozen=True)
class ColumnSearches:
    """What searches have to open in one version of a table."""

    files: int
    # Columns that were too many to look at.
    left_out: int
    columns: list[ColumnSearch]

    @classmethod
    def of(cls, stored: dict[str, Any]) -> Self:
        """Return them as they were before they were stored."""
        columns = [ColumnSearch(**each) for each in stored["columns"]]
        return cls(stored["files"], stored["left_out"], columns)


def _places(low: pa.ChunkedArray, high: pa.ChunkedArray) -> tuple[list[int], list[int], list[bool]]:
    """Return the place of each limit when all are put in order, and which files have both.

    A file without them can have any value, so its range is from the first place to the last.
    """
    known = pc.and_(pc.is_valid(low), pc.is_valid(high)).to_pylist()
    if not any(known):
        return [0] * len(low), [0] * len(low), known
    both = pa.chunked_array([*low.chunks, *high.chunks], type=low.type)
    ranks = pc.rank(both, sort_keys="ascending", tiebreaker="dense").to_pylist()
    lows, highs = ranks[: len(low)], ranks[len(low) :]
    # Damaged limits say nothing.
    known = [has and start <= end for has, start, end in zip(known, lows, highs, strict=True)]
    last = max((end for has, end in zip(known, highs, strict=True) if has), default=0)
    return (
        [start if has else 0 for has, start in zip(known, lows, strict=True)],
        [end if has else last for has, end in zip(known, highs, strict=True)],
        known,
    )


def _sets(specs: Sequence[int], parts: Sequence[str | None]) -> Iterator[tuple[int, list[int]]]:
    """Return sets of files, and whether to add or take away those that a search of it opens.

    Files of other partitions don't have the value. But that can only be said within one way of
    partitioning, because a table can change it.
    """
    of_spec, of_part = defaultdict(list), defaultdict(list)
    for place, (spec, part) in enumerate(zip(specs, parts, strict=True)):
        if part is not None:
            of_spec[spec].append(place)
            of_part[spec, part].append(place)
    yield from ((-1, places) for places in of_spec.values())
    yield from ((1, places) for places in of_part.values())


def _search(column: ColumnFiles, sizes: Sequence[int], specs: Sequence[int]) -> ColumnSearch:
    if column.low is None or column.high is None:
        return ColumnSearch(column.id, column.path, column.bytes, None, None, None)
    low, high, known = _places(column.low, column.high)
    # Only these can have a value.
    full = [place for place, empty in enumerate(column.empty) if not empty]
    if not full:
        return ColumnSearch(column.id, column.path, column.bytes, 0.0, 0.0, 0)
    low, high = [low[place] for place in full], [high[place] for place in full]
    parts = [column.parts[place] if column.parts else None for place in full]
    weights = [sizes[place] for place in full]
    sets = [(1, list(range(len(full)))), *_sets([specs[place] for place in full], parts)]

    # Nothing is known about the values of the others. If that is so for all, any file will do.
    asked = [known[place] for place in full]
    if not any(asked):
        asked = [True] * len(full)

    def average(of: Sequence[int]) -> float:
        total = 0
        for sign, places in sets:
            opened = covered(*([values[place] for place in places] for values in (low, high, of)))
            total += sign * sum(
                size for place, size in zip(places, opened, strict=True) if asked[place]
            )
        return total / sum(asked)

    return ColumnSearch(
        id=column.id,
        path=column.path,
        bytes=column.bytes,
        files=average([1] * len(full)),
        part=average(weights) / (sum(sizes) or 1),
        without_limits=sum(
            part is None and not known[place] for place, part in zip(full, parts, strict=True)
        )
        if column.has_limits
        else None,
    )


def find_searches(
    columns: Sequence[ColumnFiles], sizes: Sequence[int], specs: Sequence[int], left_out: int
) -> ColumnSearches:
    """Say for each column what a search for one value has to open.

    The value is one that the table has: on average over its files, from the middle of each.

    Args:
        columns: What the metadata says about each.
        sizes: The size of each data file.
        specs: Which way of partitioning each file was written with.
        left_out: How many columns were too many to look at.
    """
    return ColumnSearches(len(sizes), left_out, [_search(each, sizes, specs) for each in columns])
