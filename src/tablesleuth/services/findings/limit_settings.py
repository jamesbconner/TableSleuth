"""Lets the user change the limits, for all tables."""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Final, Literal

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tablesleuth.db import AppSetting
from tablesleuth.services.findings.facts import LEVELS, Level
from tablesleuth.services.findings.limits import Limits

logger = logging.getLogger(__name__)

_NAME: Final = "limits"
# PostgreSQL and browsers both handle whole numbers up to here without losing digits.
_LARGEST: Final = 2**53 - 1


class LimitError(ValueError):
    """A limit makes no sense. The message is safe to show."""


@dataclass(frozen=True)
class LimitKind:
    """What a limit is about."""

    # The rule that uses it. The size of a small file belongs to two.
    rule: str
    label: str
    unit: Literal["count", "bytes", "percent", "times"]
    # Which level each number is for. Empty for a single number that only decides if it counts.
    levels: tuple[Level, ...] = ()


_TWO: Final[tuple[Level, ...]] = ("low", "medium")

KINDS: Final[dict[str, LimitKind]] = {
    "small_file_bytes": LimitKind("small_files", "A file or partition is small below", "bytes"),
    "target_file_bytes": LimitKind(
        "small_files", "Size compaction aims for, if the table doesn't say", "bytes"
    ),
    "removable_files": LimitKind(
        "small_files", "Files that compaction would remove", "count", LEVELS
    ),
    "removable_part": LimitKind("small_files", "And as a part of all files", "percent"),
    "small_partitions": LimitKind("small_partitions", "Small partitions", "count", LEVELS),
    "small_partitions_part": LimitKind(
        "small_partitions", "And as a part of all partitions", "percent"
    ),
    "uneven_times": LimitKind("uneven_partitions", "Times the usual size", "times", _TWO),
    "uneven_bytes": LimitKind("uneven_partitions", "And a size of at least", "bytes"),
    "deleted_part": LimitKind(
        "deleted_rows", "Deleted part of the stored rows", "percent", ("medium", "high")
    ),
    "delete_files": LimitKind("deleted_rows", "Or delete files", "count", _TWO),
    "delete_files_part": LimitKind(
        "deleted_rows", "With delete files compared to data files", "percent"
    ),
    "equality_deletes": LimitKind(
        "equality_deletes", "Files with equality deletes", "count", LEVELS
    ),
    "old_snapshots": LimitKind("old_snapshots", "Snapshots older than wanted", "count", LEVELS),
    "old_snapshots_part": LimitKind("old_snapshots", "And as a part of all snapshots", "percent"),
    "removable_manifests": LimitKind(
        "many_manifests", "Manifests that rewriting would remove", "count", LEVELS
    ),
    "removable_manifests_part": LimitKind(
        "many_manifests", "And as a part of all manifests", "percent"
    ),
    "manifest_bytes": LimitKind(
        "many_manifests", "Size of a manifest, if the table doesn't say", "bytes"
    ),
    "statistics_changed": LimitKind(
        "outdated_statistics", "Rows changed since, compared to those stored", "percent", _TWO
    ),
    "searched_files": LimitKind("without_limits", "In tables with a number of data files", "count"),
    "unused_part": LimitKind("unused_files", "Unused part of what is stored", "percent", LEVELS),
    "unused_files": LimitKind("unused_files", "And a number of files", "count"),
    "log_intervals": LimitKind("long_log", "Times the table's own interval", "times", LEVELS),
    "log_commits": LimitKind("long_log", "And a number of commits", "count"),
    "order_part_read": LimitKind(
        "worn_off_order", "Part of the data that a filter reads", "percent", _TWO
    ),
    "ordered_files": LimitKind("worn_off_order", "In partitions with a number of files", "count"),
    "ordered_bytes": LimitKind("worn_off_order", "And a size of at least", "bytes"),
    "copied_times": LimitKind(
        "costly_changes", "Rows copied for each changed row", "times", LEVELS
    ),
    "copied_rows": LimitKind("costly_changes", "And rows copied in all", "count"),
}


def values_of(limits: Limits, name: str) -> list[float]:
    """Return the numbers of a limit, also when there is only one."""
    value = getattr(limits, name)
    return list(value) if isinstance(value, tuple) else [value]


def _check(name: str, values: Sequence[float]) -> int | float | tuple[int | float, ...]:
    """Return a limit as rules expect it.

    Raises:
        LimitError: It makes no sense.
    """
    kind = KINDS.get(name)
    if kind is None:
        raise LimitError(f"There is no limit with the name {name}")
    if len(values) != max(len(kind.levels), 1):
        raise LimitError(f"{kind.label}: a number is missing")
    if kind.unit == "percent":
        if not all(0 < value <= 1 for value in values):
            raise LimitError(f"{kind.label}: a percentage has to be above 0 and at most 100")
        found = tuple(float(value) for value in values)
    else:
        if not all(1 <= value <= _LARGEST and value == int(value) for value in values):
            raise LimitError(f"{kind.label}: only whole numbers from 1 are possible")
        found = tuple(int(value) for value in values)
    if any(low >= high for low, high in pairwise(found)):
        raise LimitError(f"{kind.label}: each level needs a higher number than the one before")
    return found if kind.levels else found[0]


def make_limits(changed: Mapping[str, Sequence[float]]) -> Limits:
    """Return the defaults with some changes.

    Raises:
        LimitError: One of them makes no sense.
    """
    checked: dict[str, Any] = {name: _check(name, values) for name, values in changed.items()}
    return Limits(**checked)


async def load_limits(session: AsyncSession) -> Limits:
    """Return the limits that apply now."""
    row = await session.get(AppSetting, _NAME, populate_existing=True)
    limits: dict[str, Any] = {}
    for name, values in (row.value if row else {}).items():
        try:
            limits[name] = _check(name, values)
        except LimitError:
            # Another version of the application can have stored it.
            logger.warning("The stored limit %s no longer fits, so its default applies", name)
    return Limits(**limits)


async def save_limits(session: AsyncSession, values: Mapping[str, Sequence[float]]) -> Limits:
    """Replace all limits. The next inspections use them.

    Args:
        session: Database session.
        values: The limits that differ from the defaults. The others get their default back.

    Raises:
        LimitError: One of them makes no sense. Then nothing changes.
    """
    limits, defaults = make_limits(values), Limits()
    changed = {
        name: values_of(limits, name)
        for name in KINDS
        if getattr(limits, name) != getattr(defaults, name)
    }
    if changed:
        row = insert(AppSetting).values(name=_NAME, value=changed)
        await session.execute(
            row.on_conflict_do_update(
                index_elements=[AppSetting.name], set_={"value": row.excluded.value}
            )
        )
    else:
        await session.execute(delete(AppSetting).where(AppSetting.name == _NAME))
    await session.commit()
    return limits
