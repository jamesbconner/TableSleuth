"""Rules that only fit Iceberg tables."""

from collections import defaultdict
from datetime import datetime, timedelta
from math import ceil
from typing import TYPE_CHECKING

import pyarrow.compute as pc

from tablesleuth.services.findings.facts import (
    AWS_COMPACTS,
    BAD_NUMBER,
    Evidence,
    IcebergFacts,
    NotKnownError,
    Problem,
    TableFacts,
    level_of,
)
from tablesleuth.services.findings.limits import Limits
from tablesleuth.services.findings.snapshots import Retention, age_of, changed_rows, old_snapshots
from tablesleuth.services.tables import whole_number

if TYPE_CHECKING:
    from tablesleuth.services.inspection.facts import SnapshotFacts

_JOBS = {"compaction": "Compaction", "snapshots": "Snapshot expiry", "files": "File cleanup"}
_WITHOUT = {
    "compaction": "Without it, small files and deleted rows build up.",
    "snapshots": "Without it, old snapshots stay, and so do the files that only they use.",
    "files": "Without it, files that no snapshot uses are kept and paid for.",
}


def _of_iceberg(facts: TableFacts) -> IcebergFacts:
    if facts.iceberg is None:
        raise NotKnownError("The table's metadata could not be read")
    return facts.iceberg


def equality_deletes(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find deletes that name values in place of rows."""
    files = facts.of_kind("equality deletes")
    level = level_of(len(files), limits.equality_deletes)
    if level is None:
        return None
    evidence = [Evidence("Files with equality deletes", len(files))]
    if files["rows"].null_count == 0:
        evidence.append(Evidence("Deletes in them", pc.sum(files["rows"]).as_py()))
    return Problem(
        level=level,
        evidence=evidence,
        limit="Any are left",
        why=(
            "A reader has to compare each row with them, which is slower than other deletes, and "
            "some engines can't read such a table at all."
        ),
        advice=(
            AWS_COMPACTS
            if facts.in_s3_tables
            else "Compact the table in the way that also removes deleted rows."
        ),
        command=None if facts.in_s3_tables else facts.commands.compact_deletes,
        athena=facts.athena.compact_deletes,
    )


def _number(facts: TableFacts, name: str, default: int) -> int:
    value = facts.properties.get(name)
    if value is None:
        return default
    number = whole_number(value)
    if number is None:
        raise NotKnownError(f"The table's property {name} is not a number")
    return number


def _retention(facts: TableFacts) -> Retention:
    """Return how long the table wants to keep its snapshots."""
    if facts.maintenance is not None:
        # AWS has its own settings, and doesn't use those in the table's properties.
        [job] = [each for each in facts.maintenance.jobs if each.kind == "snapshots"]
        hours, count = (job.settings.get(n) for n in ("maxSnapshotAgeHours", "minSnapshotsToKeep"))
        if not isinstance(hours, int) or not isinstance(count, int):
            raise NotKnownError("AWS's settings for snapshots could not be read")
        return Retention(age_of(hours * 3_600_000), count)
    if facts.in_s3_tables:
        raise NotKnownError(facts.maintenance_error)
    day = 86_400_000
    ref_age = "history.expire.max-ref-age-ms"
    return Retention(
        # Iceberg's own defaults.
        age_of(_number(facts, "history.expire.max-snapshot-age-ms", 5 * day)),
        _number(facts, "history.expire.min-snapshots-to-keep", 1),
        age_of(_number(facts, ref_age, 0)) if ref_age in facts.properties else None,
    )


def _age(age: timedelta) -> str:
    if age >= timedelta(days=2):
        return f"{age.days:,} days"
    hours = age // timedelta(hours=1)
    return f"{hours} hours" if hours >= 2 else "Under 2 hours"


def _expiry(facts: TableFacts) -> tuple[str, str | None]:
    if facts.in_s3_tables:
        return (
            "AWS removes them from tables in S3 Tables by itself. See its state in the overview.",
            None,
        )
    return (
        "Expire them. This deletes the files that only they use, so you can no longer go back to "
        "them.",
        facts.commands.expire,
    )


def _expired_snapshots(facts: TableFacts) -> list[SnapshotFacts]:
    """Return the snapshots that the table's own settings no longer want.

    Raises:
        NotKnownError: The settings can't be read.
    """
    if facts.properties.get("gc.enabled", "true").lower() == "false":
        # Iceberg refuses to expire anything then, because other tables can use the same files.
        return []
    return old_snapshots(_of_iceberg(facts), _retention(facts))


def find_expired(facts: TableFacts) -> tuple[list[SnapshotFacts] | None, str | None]:
    """Return the snapshots that expiring would remove, or None and why that is not known."""
    try:
        return _expired_snapshots(facts), None
    except NotKnownError as exc:
        return None, str(exc)
    except ArithmeticError, ValueError:
        return None, BAD_NUMBER


def many_old_snapshots(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find snapshots that the table's own settings no longer want."""
    known, old = _of_iceberg(facts), _expired_snapshots(facts)
    level = level_of(len(old), limits.old_snapshots)
    if level is None or len(old) < len(known.snapshots) * limits.old_snapshots_part:
        return None
    oldest: datetime = min(each.committed_at for each in old)
    advice, command = _expiry(facts)
    evidence = [
        Evidence("Snapshots", len(known.snapshots)),
        Evidence("Older than wanted", len(old)),
        Evidence("Age of the oldest", _age(known.now - oldest), "text"),
        Evidence("Wanted age", _age(_retention(facts).age), "text"),
    ]
    if known.unused is not None:
        evidence += [
            Evidence("Files that only they use", known.unused.files),
            Evidence("Their size", known.unused.bytes, "bytes"),
        ]
    return Problem(
        level=level,
        evidence=evidence,
        limit=(
            f"At least {limits.old_snapshots[0]} snapshots, and at least "
            f"{limits.old_snapshots_part:.0%} of all, are older than the settings for this table "
            "want. Those that a branch or tag keeps don't count"
        ),
        why=(
            "Each one keeps files that newer snapshots may no longer need, which you pay for, and "
            "makes the metadata larger that every query reads first."
        ),
        advice=advice,
        command=command,
        athena=facts.athena.expire,
    )


def many_manifests(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find metadata that is spread over far more files than it needs."""
    manifests = _of_iceberg(facts).manifests
    if isinstance(manifests, str):
        raise NotKnownError(manifests)
    target = _number(facts, "commit.manifest.target-size-bytes", limits.manifest_bytes)
    sizes: defaultdict[tuple[str, int], int] = defaultdict(int)
    for each in manifests:
        sizes[each.content, each.spec_id] += each.bytes
    left = sum(max(ceil(size / max(target, 1)), 1) for size in sizes.values())
    removable = len(manifests) - left
    level = level_of(removable, limits.removable_manifests)
    if level is None or removable < len(manifests) * limits.removable_manifests_part:
        return None
    evidence = [
        Evidence("Manifests", len(manifests)),
        Evidence("Manifests after rewriting, estimated", left),
    ]
    if facts.files is not None:
        evidence.append(Evidence("Files that they list", len(facts.files)))
    return Problem(
        level=level,
        evidence=evidence,
        limit=(
            f"Rewriting would remove at least {limits.removable_manifests[0]} manifests, and at "
            f"least {limits.removable_manifests_part:.0%} of all"
        ),
        why=(
            "Manifests are the files that list the table's files. Every query opens them before "
            "it reads any data, so many small ones make it start slowly."
        ),
        advice=(
            "Rewrite them. This only changes metadata, and makes a new snapshot. If the table was "
            "partitioned in another way before, that only covers the current way."
        ),
        command=facts.commands.rewrite_manifests,
    )


def outdated_statistics(facts: TableFacts, limits: Limits) -> Problem | None:
    """Find statistics that were made before much of the data changed."""
    known = _of_iceberg(facts)
    made_for = {each.snapshot_id for each in known.statistics if each.kind == "columns"}
    if not made_for or known.current is None:
        return None
    changed, total = changed_rows(known, made_for)
    if not total:
        return None
    level = level_of(changed / total, limits.statistics_changed, ("low", "medium"))
    if level is None:
        return None
    return Problem(
        level=level,
        evidence=[
            Evidence("Rows added or deleted since, at least", changed),
            Evidence("Rows stored now", total),
        ],
        limit=(
            f"Rows were added or deleted since the newest statistics, at least "
            f"{limits.statistics_changed[0]:.0%} of those stored now"
        ),
        why=(
            "Engines use the number of different values in a column to choose the order of joins. "
            "With old numbers they choose badly, or leave the statistics out."
        ),
        advice="Compute them again. This reads the whole table.",
        command=facts.commands.statistics,
    )


def aws_maintenance(facts: TableFacts, _: Limits) -> list[Problem]:
    """Find maintenance by AWS that fails or is turned off."""
    if not facts.in_s3_tables:
        return []
    if facts.maintenance is None:
        raise NotKnownError(facts.maintenance_error)
    problems = []
    for job in facts.maintenance.jobs:
        if job.state not in ("failed", "disabled"):
            continue
        failed = job.state == "failed"
        evidence = [
            Evidence("Job", _JOBS[job.kind], "text"),
            Evidence("State", "Failed" if failed else "Turned off", "text"),
        ]
        if failed and job.failure:
            evidence.append(Evidence("AWS says", job.failure, "text"))
        problems.append(
            Problem(
                level="medium" if failed else "low",
                subject=job.kind,
                evidence=evidence,
                limit="A job failed the last time that it ran, or is turned off",
                why=_WITHOUT[job.kind],
                advice=(
                    "Fix what AWS names, and it tries again by itself."
                    if failed
                    else "Turn it on in S3 Tables, unless you do this work yourself."
                ),
            )
        )
    return problems
