"""Rules that only fit Delta tables."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import accumulate
from typing import Any, Final

import pyarrow.compute as pc

from tablesleuth.services.findings.facts import (
    DeltaFacts,
    Evidence,
    Layout,
    NotKnownError,
    Problem,
    TableFacts,
    level_of,
)
from tablesleuth.services.findings.limits import MB, Limits
from tablesleuth.services.tables import whole_number

# Delta's own default.
_CHECKPOINT_INTERVAL: Final = 10
# A column with fewer different limits, such as a flag, can't be spread over more files.
_FEWEST_VALUES: Final = 10


def _of_delta(facts: TableFacts) -> DeltaFacts:
    if facts.delta is None:
        raise NotKnownError("The table's log could not be read")
    return facts.delta


def unused_files(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find files that only versions past the retention time use."""
    unused = _of_delta(facts).unused
    if isinstance(unused, str):
        raise NotKnownError(unused)
    live = pc.sum(facts.of_kind("data")["bytes"]).as_py() or 0
    if unused.files < limits.unused_files or unused.bytes == 0:
        return None
    part = unused.bytes / (unused.bytes + live)
    level = level_of(part, limits.unused_part)
    if level is None:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence("Files, at least", unused.files),
            Evidence("Their size", unused.bytes, "bytes"),
            Evidence("Size of the current version", live, "bytes"),
        ],
        limit=(
            f"At least {limits.unused_files} files were removed longer ago than the table's "
            f"retention time, and they are at least {limits.unused_part[0]:.0%} of what is stored"
        ),
        why="They are paid for, but the current version doesn't need them.",
        advice=(
            "Delete them with VACUUM. Older versions that need these files can't be read "
            "afterwards."
        ),
        command=facts.commands.vacuum,
    )


def long_log(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find a log that has grown long since its last checkpoint."""
    commits = _of_delta(facts).commits_since_checkpoint
    text = facts.properties.get("delta.checkpointInterval", str(_CHECKPOINT_INTERVAL))
    interval = whole_number(text)
    if not interval:
        raise NotKnownError("The table's property delta.checkpointInterval is not a number")
    level = level_of(commits / interval, limits.log_intervals)
    if level is None or commits < limits.log_commits:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence("Commits since the last checkpoint", commits),
            Evidence("Commits between checkpoints, as set", interval),
        ],
        limit=(
            f"At least {limits.log_commits} commits, and {limits.log_intervals[0]} times as many "
            "as the table's setting"
        ),
        why="Opening the table reads every commit since the last checkpoint, one file each.",
        advice=(
            "Make a checkpoint, for example with create_checkpoint() of the Python package "
            "deltalake. Then check why the writers don't: most make one by themselves."
        ),
    )


def _part_read(ranges: list[tuple[Any, Any]], sizes: list[int]) -> float | None:
    """Return the part of the data that a filter on one value has to read, on average.

    Each file is asked for the value in the middle of its range. The middle is found by counting,
    so that this works for text and dates as well.

    Returns:
        None when the column has too few different values to say.
    """
    limits = sorted({value for each in ranges for value in each})
    if len(limits) < _FEWEST_VALUES:
        return None
    low = [bisect_left(limits, each[0]) for each in ranges]
    high = [bisect_left(limits, each[1]) for each in ranges]
    # The size of all files that start, or end, up to each place.
    starts = sorted(zip(low, sizes, strict=True))
    ends = sorted(zip(high, sizes, strict=True))
    started = [0, *accumulate(size for _, size in starts)]
    ended = [0, *accumulate(size for _, size in ends)]
    first, last = [place for place, _ in starts], [place for place, _ in ends]
    read = 0
    for start, end, size in zip(low, high, sizes, strict=True):
        middle = (start + end) / 2
        read += size * (started[bisect_right(first, middle)] - ended[bisect_left(last, middle)])
    return float(read / sum(sizes) ** 2)


def _parts_read(layout: Layout, limits: Limits) -> dict[str, float]:
    """Return for each column what part of the data a filter on it reads."""
    groups = defaultdict(list)
    for place, partition in enumerate(layout.partitions):
        groups[partition].append(place)
    # Files are only put in order within a partition, and a small one is read quickly anyway.
    large = [
        places
        for places in groups.values()
        if len(places) >= limits.ordered_files
        and sum(layout.bytes[place] for place in places) >= limits.ordered_bytes
    ]
    found = {}
    for column, ranges in layout.ranges.items():
        parts, weights = [], []
        for places in large:
            known = [place for place in places if None not in ranges[place]]
            if len(known) < len(places):
                raise NotKnownError(f"Some files have no smallest and largest value of {column}")
            sizes = [layout.bytes[place] for place in known]
            part = _part_read([ranges[place] for place in known], sizes)
            if part is not None:
                parts.append(part * sum(sizes))
                weights.append(sum(sizes))
        if parts:
            found[column] = sum(parts) / sum(weights)
    return found


def worn_off_order(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find clustering or Z-order that later writes have mixed up."""
    layout = _of_delta(facts).layout
    if isinstance(layout, str):
        raise NotKnownError(layout)
    parts = _parts_read(layout, limits) if layout else {}
    if layout is None or not parts:
        return None
    # Z-order favors columns with many different values, and the others stay spread out. So a table
    # is only out of order when not even its best column is in order.
    level = level_of(min(parts.values()), limits.order_part_read)
    if level is None:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence(f"Data that a filter on {column} reads", part, "percent")
            for column, part in parts.items()
        ],
        limit=(
            f"Even in the best of these columns, a filter on one value reads at least "
            f"{limits.order_part_read[0]:.0%} of the data. "
            f"Only partitions with at least {limits.ordered_files} files and "
            f"{limits.ordered_bytes // MB:,} MB count"
        ),
        why=(
            f"The table is {'clustered' if layout.clustered else 'Z-ordered'} by "
            f"{', '.join(layout.columns)}, so that filters can skip files. Newer files are not in "
            "that order, and have to be read."
        ),
        advice="Put them in order again.",
        command=facts.commands.compact
        if layout.clustered
        else facts.commands.z_order(layout.columns),
    )


_CHANGES: Final = {"DELETE", "UPDATE", "MERGE"}


def _metric(metrics: dict[str, Any], *names: str) -> int:
    """Add up some metrics. Spark and delta-rs spell the same names differently."""
    plain = {name.replace("_", "").lower(): value for name, value in metrics.items()}
    found = [str(plain.get(name, 0)) for name in names]
    return sum(whole_number(value) or 0 for value in found)


def costly_changes(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find updates and deletes that copy many rows to change a few."""
    if facts.properties.get("delta.enableDeletionVectors", "").lower() == "true":
        # Later changes only mark rows, so what earlier ones cost no longer matters.
        return None
    changes = copied = changed = 0
    for each in _of_delta(facts).changes:
        metrics = each.summary.get("operationMetrics")
        if each.operation not in _CHANGES or not isinstance(metrics, dict):
            continue
        changes += 1
        copied += _metric(metrics, "numcopiedrows", "numtargetrowscopied")
        changed += _metric(
            metrics,
            "numdeletedrows",
            "numupdatedrows",
            "numtargetrowsdeleted",
            "numtargetrowsupdated",
        )
    if changed == 0 or copied < limits.copied_rows:
        return None
    level = level_of(copied / changed, limits.copied_times)
    if level is None:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence("Updates, deletes and merges", changes),
            Evidence("Rows they changed", changed),
            Evidence("Rows they only copied", copied),
            Evidence("Copied for each changed row", round(copied / changed, 1), "times"),
        ],
        limit=(
            f"At least {limits.copied_rows:,} rows were copied, and at least "
            f"{limits.copied_times[0]} for each changed one, in the versions that the log still has"
        ),
        why=(
            "To change one row, the whole file with it is written again. That makes changes slow, "
            "and leaves the old files behind."
        ),
        advice=(
            "Turn on deletion vectors, which only mark the rows. Engines that don't know them "
            "can't read the table afterwards."
        ),
        command=facts.commands.deletion_vectors,
    )
