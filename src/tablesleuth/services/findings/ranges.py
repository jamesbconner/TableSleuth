"""Works out which files can have a value, from the smallest and largest value in each."""

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from itertools import accumulate


def covered(low: Sequence[int], high: Sequence[int], sizes: Sequence[int]) -> list[int]:
    """Say how much a search for one value has to read, for a value from each of the files.

    Each file is asked for the value in the middle of its range.

    Args:
        low: The place of each file's smallest value, when all values are put in order.
        high: The same for its largest value.
        sizes: The size of each file, or 1 to count them.

    Returns:
        For each file, the size of all files that can have its value.
    """
    # The size of all files that start, or end, up to each place.
    starts = sorted(zip(low, sizes, strict=True))
    ends = sorted(zip(high, sizes, strict=True))
    started = [0, *accumulate(size for _, size in starts)]
    ended = [0, *accumulate(size for _, size in ends)]
    first, last = [place for place, _ in starts], [place for place, _ in ends]
    middles = ((start + end) / 2 for start, end in zip(low, high, strict=True))
    return [
        started[bisect_right(first, middle)] - ended[bisect_left(last, middle)]
        for middle in middles
    ]
