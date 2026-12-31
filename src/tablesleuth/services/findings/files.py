"""Rules about the files of a table, for both formats."""

from collections.abc import Sequence
from math import ceil
from statistics import median

import pyarrow.compute as pc

from tablesleuth.services.findings.facts import (
    LEVELS,
    Evidence,
    Level,
    NotKnownError,
    Problem,
    TableFacts,
)
from tablesleuth.services.findings.limits import MB, Limits


def _level(value: float, limits: Sequence[float], levels: Sequence[Level] = LEVELS) -> Level | None:
    """Return the level of the last limit that a value reaches."""
    passed = sum(value >= limit for limit in limits)
    return levels[passed - 1] if passed else None


def _target(facts: TableFacts, limits: Limits) -> int:
    """Return the size that compaction aims for."""
    for name in ("write.target-file-size-bytes", "delta.targetFileSize"):
        # Delta also allows forms such as "100mb", for which the default is close enough.
        value = facts.properties.get(name, "")
        if value.isdecimal() and int(value) > 0:
            return int(value)
    return limits.target_file_bytes


def small_files(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find small files that compaction can merge, which it only does within a partition."""
    partitions = facts.partitions(limits.small_file_bytes)
    target = max(_target(facts, limits), limits.small_file_bytes)
    files = sum(each.files for each in partitions)
    removable = sum(
        # Files without any bytes still leave one behind.
        each.small_files - max(ceil(each.small_bytes / target), 1)
        for each in partitions
        if each.small_files
    )
    level = _level(removable, limits.removable_files)
    if level is None or removable < files * limits.removable_part:
        return None
    advice = (
        "AWS compacts tables in S3 Tables by itself. See its state in the overview."
        if facts.in_s3_tables
        else "Compact the table. This merges files within each partition."
    )
    return Problem(
        level=level,
        evidence=[
            Evidence("Data files", files),
            Evidence("Small ones", sum(each.small_files for each in partitions)),
            Evidence("Files after compaction, estimated", files - removable),
        ],
        limit=(
            f"Compaction would remove at least {limits.removable_files[0]} files, and at least "
            f"{limits.removable_part:.0%} of all. A file is small below "
            f"{limits.small_file_bytes // MB} MB"
        ),
        why="Every file has to be opened, so many small ones make queries and planning slow.",
        advice=advice,
        command=None if facts.in_s3_tables else facts.commands.compact,
    )


def small_partitions(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find partitions that are so small that compaction can't make proper files."""
    partitions = facts.partitions(limits.small_file_bytes)
    if not facts.partitioned or not partitions:
        return None
    small = sum(each.bytes < limits.small_file_bytes for each in partitions)
    level = _level(small, limits.small_partitions)
    if level is None or small < len(partitions) * limits.small_partitions_part:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence("Partitions", len(partitions)),
            Evidence("Small ones", small),
            Evidence("Usual size", round(median(each.bytes for each in partitions)), "bytes"),
        ],
        limit=(
            f"At least {limits.small_partitions[0]} partitions, and at least "
            f"{limits.small_partitions_part:.0%} of all, hold less than "
            f"{limits.small_file_bytes // MB} MB"
        ),
        why=(
            "Files are never merged across partitions, so each of these keeps at least one small "
            "file. Compaction can't change that."
        ),
        advice=(
            "Partition by something coarser, such as months in place of days. Data that is there "
            "already keeps its layout until it is written again."
        ),
    )


def uneven_partitions(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find a partition that is far larger than the others."""
    partitions = facts.partitions(limits.small_file_bytes)
    # With fewer than three, no size is the usual one.
    if not facts.partitioned or len(partitions) < 3:
        return None
    largest = max(partitions, key=lambda each: each.bytes)
    usual = median(each.bytes for each in partitions)
    if largest.bytes < limits.uneven_bytes or usual == 0:
        return None
    times = largest.bytes / usual
    level = _level(times, limits.uneven_times)
    if level is None:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence("Largest partition", largest.label, "text"),
            Evidence("Its size", largest.bytes, "bytes"),
            Evidence("Usual size", round(usual), "bytes"),
            Evidence("Difference", round(times, 1), "times"),
        ],
        limit=(
            f"The largest partition has at least {limits.uneven_times[0]} times the usual size, "
            f"and at least {limits.uneven_bytes // MB:,} MB"
        ),
        why=(
            "Work is split by partition, so a query or a write waits for the largest one while "
            "the others are done."
        ),
        advice=(
            "Check whether the data belongs there, such as rows without a value. If it does, "
            "partition by something that spreads it better."
        ),
    )


def deleted_rows(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find deletes that readers have to apply again and again."""
    data = facts.of_kind("data")
    delete_files = len(facts.of_kind("position deletes", "equality deletes"))
    marks = facts.of_kind("position deletes", "deletion vector")
    if len(data) == 0 or (delete_files == 0 and len(marks) == 0):
        return None
    if data["rows"].null_count or marks["rows"].null_count:
        raise NotKnownError("The table doesn't say how many rows its files have")
    stored = pc.sum(data["rows"]).as_py()
    # A row can be marked twice, so this is the most that it can be.
    deleted = min((pc.sum(marks["rows"]).as_py() or 0) / stored, 1.0) if stored else 0.0

    by_rows = _level(deleted, limits.deleted_part, ("medium", "high"))
    many = delete_files >= len(data) * limits.delete_files_part
    by_files = _level(delete_files, limits.delete_files) if many else None
    found = [level for level in (by_rows, by_files) if level is not None]
    if not found:
        return None
    return Problem(
        level=max(found, key=LEVELS.index),
        evidence=[
            Evidence("Deleted rows that are still stored, at most", deleted, "percent"),
            Evidence("Delete files", delete_files),
            Evidence("Data files", len(data)),
        ],
        limit=(
            f"At least {limits.deleted_part[0]:.0%} of the rows are deleted, or there are at "
            f"least {limits.delete_files[0]} delete files and one for every "
            f"{round(1 / limits.delete_files_part)} data files"
        ),
        why="Every query reads the deleted rows too, and then leaves them out.",
        advice=(
            "AWS compacts tables in S3 Tables by itself. See its state in the overview."
            if facts.in_s3_tables
            else "Compact the table in the way that also removes deleted rows."
        ),
        command=None if facts.in_s3_tables else facts.commands.compact_deletes,
    )
