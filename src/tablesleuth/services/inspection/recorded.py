"""Reads what the writer of a snapshot recorded about it."""

import json
from typing import Any, Final

from tablesleuth.services.tables import writer_of

# Shown in places of their own.
_SHOWN: Final = {
    "clientVersion",
    "engine-name",
    "engine-version",
    "engineInfo",
    "inCommitTimestamp",
    "operation",
    "operationMetrics",
    "timestamp",
}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def recorded_by_writer(summary: dict[str, Any]) -> tuple[str | None, dict[str, str]]:
    """Return which engine wrote a snapshot, if it says so, and what it recorded, by name."""
    # Spark and delta-rs have different names for it.
    engine = summary.get("engineInfo") or summary.get("clientVersion")
    metrics = summary.get("operationMetrics")
    recorded = {name: value for name, value in summary.items() if name not in _SHOWN}
    if isinstance(metrics, dict):
        recorded |= metrics
    return (
        engine if isinstance(engine, str) else writer_of(summary),
        {name: _text(recorded[name]) for name in sorted(recorded) if recorded[name] is not None},
    )
