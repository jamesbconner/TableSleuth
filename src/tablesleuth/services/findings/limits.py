"""From when on something counts as a problem."""

from dataclasses import dataclass

MB = 1_000_000


@dataclass(frozen=True)
class Limits:
    """The limits that rules use, with the reason for each default.

    Where there are two or three numbers, they are for the levels low, medium and high.
    """

    # Opening a file costs about as much as reading several megabytes. Compaction itself aims for
    # 128 MB or more, so files below a quarter of that are clearly worth merging.
    small_file_bytes: int = 32 * MB
    # What compaction makes when the table doesn't say. Iceberg's own default is 512 MB and Delta's
    # is 1 GB, so the number of files that would be left is rather too high than too low.
    target_file_bytes: int = 128 * MB
    # How many files compaction would remove. Fewer than ten save nothing that anyone notices.
    removable_files: tuple[int, int, int] = (10, 100, 1000)
    # Also at least this part of all files, or a large table would always have a finding.
    removable_part: float = 0.5
    # How many partitions hold less than a small file.
    small_partitions: tuple[int, int, int] = (10, 100, 1000)
    small_partitions_part: float = 0.5
    # How many times the usual size the largest partition has. Days and regions often differ by a
    # few times, so 0.6's limit of three found something in most tables.
    uneven_times: tuple[int, int] = (10, 100)
    # A partition below this is read quickly, however uneven it is.
    uneven_bytes: int = 1000 * MB
    # The part of the stored rows that is deleted. 0.6 started at 10%, and Iceberg's compaction
    # rewrites a file by itself from 30%.
    deleted_part: tuple[float, float] = (0.1, 0.3)
    # Delete files for each data file. 0.6 used the same number.
    delete_files_part: float = 0.2
    delete_files: tuple[int, int] = (10, 1000)
    # Files with equality deletes. Even one keeps some engines from reading the table.
    equality_deletes: tuple[int, int, int] = (1, 100, 1000)
    # Snapshots that are older than the table wants. Someone who expires them once a week always
    # has a few, so they also have to be at least this part of all.
    old_snapshots: tuple[int, int, int] = (10, 100, 1000)
    old_snapshots_part: float = 0.5
    # How many manifests rewriting them would remove. Iceberg merges them by itself once there are a
    # hundred, so fewer than that come and go. Planning a query opens each one.
    removable_manifests: tuple[int, int, int] = (100, 500, 2000)
    removable_manifests_part: float = 0.5
    # About what Iceberg makes when the table doesn't say, which is 8 MiB.
    manifest_bytes: int = 8 * MB
    # The rows that changed since the statistics were made, as a part of those stored now.
    statistics_changed: tuple[float, float] = (0.1, 0.5)
    # With fewer files than this, opening all of them costs little.
    searched_files: int = 10
    # Unused files, by size, as a part of all that is stored. The first two are 0.6's.
    unused_files: int = 10
    unused_part: tuple[float, float, float] = (0.15, 0.3, 0.7)
    # Commits since the last checkpoint, in times of the table's own interval. Some writers are a
    # little late, and 0.6 started at twenty commits too.
    log_commits: int = 20
    log_intervals: tuple[int, int, int] = (2, 10, 50)
    # What a filter on one value reads. In good order it is a few percent, or more with several
    # columns. When as much data without order was added as there was, it is about half.
    order_part_read: tuple[float, float] = (0.3, 0.6)
    ordered_files: int = 10
    ordered_bytes: int = 1000 * MB
    # Rows copied for each changed row. The first two are 0.6's.
    copied_times: tuple[int, int, int] = (10, 20, 100)
    copied_rows: int = 1_000_000
