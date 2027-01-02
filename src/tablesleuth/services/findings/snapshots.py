"""Works out which snapshots a table still wants, and what changed between them."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Final

from tablesleuth.services.findings.facts import IcebergFacts, NotKnownError
from tablesleuth.services.tables import whole_number

if TYPE_CHECKING:
    from tablesleuth.services.inspection.facts import SnapshotFacts

# A century. Dates can't go back as far as some tables ask for.
_LONGEST_MS: Final = 100 * 365 * 86_400_000


@dataclass(frozen=True)
class Retention:
    """What applies where a branch or tag says nothing itself."""

    age: timedelta
    count: int
    # How long branches and tags are kept, other than main. None is for good.
    ref_age: timedelta | None = None


def _line(facts: IcebergFacts, newest: str) -> Iterator[SnapshotFacts]:
    """Return a snapshot and those that lead to it, newest first, as far as the table has them."""
    left = {each.snapshot_id: each for each in facts.snapshots}
    found = left.pop(newest, None)
    while found is not None:
        yield found
        # Taken out, so that damaged metadata can't lead in a circle.
        found = left.pop(found.parent_id, None) if found.parent_id else None


def age_of(milliseconds: int) -> timedelta:
    """Return an age. Tables often have the largest number there is, to keep things for good."""
    return timedelta(milliseconds=min(max(milliseconds, 0), _LONGEST_MS))


def _time[T: timedelta | None](milliseconds: int | None, default: T) -> timedelta | T:
    return default if milliseconds is None else age_of(milliseconds)


def old_snapshots(facts: IcebergFacts, defaults: Retention) -> list[SnapshotFacts]:
    """Return the snapshots that expiring would remove, by Iceberg's own rules."""
    now, times = facts.now, {each.snapshot_id: each.committed_at for each in facts.snapshots}
    kept: set[str] = set()
    named: set[str] = set()
    for ref in facts.refs:
        ref_age = _time(ref.max_age_ms, defaults.ref_age)
        made = times.get(ref.snapshot_id)
        if made is None:
            raise NotKnownError(f"The snapshot of the {ref.kind} {ref.name} is missing")
        if ref.name != "main" and ref_age is not None and now - made > ref_age:
            continue
        if ref.kind == "tag":
            named.add(ref.snapshot_id)
            kept.add(ref.snapshot_id)
            continue
        count = defaults.count if ref.min_snapshots is None else ref.min_snapshots
        since = now - _time(ref.max_snapshot_age_ms, defaults.age)
        keeping = True
        for place, each in enumerate(_line(facts, ref.snapshot_id)):
            named.add(each.snapshot_id)
            keeping = keeping and (place < count or each.committed_at >= since)
            if keeping:
                kept.add(each.snapshot_id)
    # Snapshots that no branch leads to, such as those that were rolled back, only go by age.
    since = now - defaults.age
    return [
        each
        for each in facts.snapshots
        if each.snapshot_id not in kept and (each.snapshot_id in named or each.committed_at < since)
    ]


def _number(snapshot: SnapshotFacts, name: str) -> int:
    number = whole_number(str(snapshot.summary.get(name, "0")))
    if number is None:
        raise NotKnownError("A snapshot doesn't say how many rows it changed")
    return number


def changed_rows(facts: IcebergFacts, made_for: set[str]) -> tuple[int, int]:
    """Return how many rows changed since one of some snapshots, and how many are stored now.

    The first number is the smallest that it can be. A change that rewrites files adds and removes
    rows that stayed the same, and only the difference between the two is certain.

    Raises:
        NotKnownError: The snapshots in between are gone, or don't say it.
    """
    changed, stored = 0, None
    for each in _line(facts, facts.current or ""):
        if stored is None:
            stored = each.numbers.stored_rows
            if stored is None:
                raise NotKnownError("The table doesn't say how many rows it has")
        if each.snapshot_id in made_for:
            return changed, stored
        # Compaction changes files, but no rows.
        if each.operation == "replace":
            continue
        added, removed = _number(each, "added-records"), _number(each, "deleted-records")
        marked = _number(each, "added-position-deletes")
        changed += max(abs(added - removed), marked)
    raise NotKnownError("The snapshot that the statistics were made for is not in this version")
