"""Checks whether TableSleuth can read a table, and says why not.

A feature counts as readable only when a table in ``tests/fixtures/tables`` proves it. A library
that opens a table without an error doesn't prove that its numbers are right.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable
from deltalake.exceptions import DeltaError
from pyiceberg import types
from pyiceberg.exceptions import (
    NoSuchIcebergTableError,
    NoSuchPropertyException,
    NoSuchTableError,
    ValidationError,
)
from pyiceberg.table import Table

from tablesleuth.schemas.tables import CatalogSource, PathSource, TableFormat, TableReport
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.connections.catalogs import open_catalog
from tablesleuth.services.connections.run import call
from tablesleuth.services.storage import rules
from tablesleuth.services.tables.open import (
    AmbiguousTableError,
    find_format,
    open_delta,
    open_iceberg,
)

logger = logging.getLogger(__name__)

# Delta's protocol lists a feature for readers only when a reader must know it. All other
# features only matter for writing.
CHECKED_DELTA_FEATURES: Final = {
    "columnMapping",
    "deletionVectors",
    "timestampNtz",
    "typeWidening",
    "v2Checkpoint",
    "vacuumProtocolCheck",
    "variantType",
}
# Every table has these, so they say nothing.
_COMMON_DELTA_FEATURES: Final = {"appendOnly", "invariants"}

UNCHECKED_ICEBERG_TYPES: Final = (
    types.GeographyType,
    types.GeometryType,
    types.TimestampNanoType,
    types.TimestamptzNanoType,
    types.UnknownType,
)


def summary_total(summary: dict[str, str], name: str) -> int | None:
    """Return a total that a writer recorded in a snapshot, or None if it didn't."""
    value = summary.get(f"total-{name}", "")
    return int(value) if value.isdecimal() else None


def _iceberg_features(table: Table, summary: dict[str, str]) -> list[str]:
    names = table.schema().column_names
    fields = [table.schema().find_field(name) for name in names]
    found = {
        "Row-level deletes": bool(summary_total(summary, "delete-files")),
        "Equality deletes": bool(summary_total(summary, "equality-deletes")),
        "Default values": any(field.initial_default is not None for field in fields),
        "Changed partitioning": len(table.specs()) > 1,
        "Branches or tags": len(table.refs()) > 1,
    }
    return [name for name, used in found.items() if used]


def _iceberg_problems(table: Table, summary: dict[str, str]) -> list[str]:
    problems = []
    if summary_total(summary, "equality-deletes"):
        problems.append(
            "It has equality deletes. Only reading the data shows how many rows they remove"
        )
    schema = table.schema()
    for name in schema.column_names:
        kind = schema.find_field(name).field_type
        if isinstance(kind, UNCHECKED_ICEBERG_TYPES):
            problems.append(f"Column {name} has the type {kind}, which has not been checked yet")
    return problems


def _has_id(table: Table) -> bool:
    return "table_uuid" in table.metadata.model_fields_set


def report_iceberg(table: Table) -> TableReport:
    """Describe an Iceberg table that could be opened."""
    snapshot = table.current_snapshot()
    known = snapshot.summary if snapshot else None
    summary = dict(known.additional_properties) if known else {}
    problems = _iceberg_problems(table, summary)
    encrypted = bool(table.properties.get("encryption.key-id"))
    if encrypted:
        problems = ["It is encrypted, which TableSleuth doesn't support"]
    # Deletes can overlap, so the total minus the deletes isn't always the number of rows.
    counted = summary_total(summary, "delete-files") == 0
    writer = [summary.get("engine-name"), summary.get("engine-version")]
    return TableReport(
        result="unreadable" if encrypted else "limited" if problems else "readable",
        format="iceberg",
        problems=problems,
        format_version=str(table.format_version),
        features=_iceberg_features(table, summary),
        last_writer=" ".join(filter(None, writer)) or None,
        # Old tables can lack an id, and then PyIceberg makes up a new one each time.
        table_id=str(table.metadata.table_uuid) if _has_id(table) else None,
        location=table.location(),
        # Without a snapshot, nothing was ever written.
        files=summary_total(summary, "data-files") if snapshot else 0,
        bytes=summary_total(summary, "files-size") if snapshot else 0,
        rows=(summary_total(summary, "records") if counted else None) if snapshot else 0,
    )


def _delta_rows(files: pa.Table) -> int | None:
    """Count the rows, or return None when a file doesn't say how many it has."""
    if files.num_rows == 0:
        return 0
    if "num_records" not in files.column_names or files["num_records"].null_count:
        return None
    rows = pc.sum(files["num_records"]).as_py()
    if "deletion_vector.cardinality" in files.column_names:
        rows -= pc.sum(files["deletion_vector.cardinality"], min_count=0).as_py()
    return int(rows)


def _delta_writer(table: DeltaTable) -> str | None:
    for commit in table.history(1):
        writer = commit.get("engineInfo") or commit.get("clientVersion")
        return str(writer) if writer else None
    return None


def report_delta(table: DeltaTable) -> TableReport:
    """Describe a Delta table that could be opened."""
    protocol = table.protocol()
    needed = set(protocol.reader_features or [])
    if protocol.min_reader_version == 2:
        # From before features had names.
        needed.add("columnMapping")
    features = needed | set(protocol.writer_features or [])
    version = f"reader {protocol.min_reader_version}, writer {protocol.min_writer_version}"
    described: dict[str, Any] = {
        "format": "delta",
        "format_version": version,
        "features": sorted(features - _COMMON_DELTA_FEATURES),
        "table_id": str(table.metadata().id),
        "location": table.table_uri,
    }
    if unchecked := sorted(needed - CHECKED_DELTA_FEATURES):
        problem = f"It uses {', '.join(unchecked)}, which TableSleuth can't read yet"
        return TableReport(result="unreadable", problems=[problem], **described)

    files = pa.table(table.get_add_actions(flatten=True))
    rows = _delta_rows(files)
    problems = [] if rows is not None else ["Some files don't say how many rows they have"]
    return TableReport(
        result="limited" if problems else "readable",
        problems=problems,
        last_writer=_delta_writer(table),
        files=files.num_rows,
        bytes=pc.sum(files["size_bytes"], min_count=0).as_py(),
        rows=rows,
        **described,
    )


def _refusal(error: Exception) -> str | None:
    """Return why a library can't read a table, or None if the error has another cause."""
    if isinstance(error, AmbiguousTableError):
        return str(error)
    text = str(error)
    if match := re.search(r"Unsupported field type: '(\w+)", text):
        return f"It has a column of type {match[1]}, which PyIceberg can't read yet"
    if match := re.search(r"(?:Unknown format version: |Input tag ')(\d+)", text):
        return f"It has format version {match[1]}, which PyIceberg can't read yet"
    if match := re.search(r"Feature '(\w+)' is not supported", text):
        return f"It uses {match[1]}, which delta-rs can't read yet"
    # Pydantic's errors about metadata that doesn't make sense are ValueErrors.
    if isinstance(error, (ValidationError, ValueError)):
        return "Its metadata is damaged, or in a form that PyIceberg doesn't know"
    if isinstance(error, DeltaError):
        return "delta-rs can't read it. It may be damaged, or need a newer version of delta-rs"
    return None


@dataclass(frozen=True)
class OpenTable:
    """A table with its report. The table is None when it can't be read."""

    report: TableReport
    table: Table | DeltaTable | None


def _examine[T: (Table, DeltaTable)](
    kind: TableFormat, open_it: Callable[[], T], describe: Callable[[T], TableReport]
) -> OpenTable:
    try:
        table = open_it()
        report = describe(table)
    except Exception as exc:
        problem = _refusal(exc)
        if problem is None:
            raise
        logger.warning("Table can't be read: %s", type(exc).__name__)
        report = TableReport(result="unreadable", format=kind, problems=[problem])
        return OpenTable(report, None)
    return OpenTable(report, None if report.result == "unreadable" else table)


def _open_in_catalog(source: CatalogSource) -> OpenTable:
    with open_catalog(source.catalog) as catalog:
        try:
            return _examine(
                "iceberg",
                lambda: catalog.load_table((*source.namespace, source.table)),
                report_iceberg,
            )
        # The second one is a table that Glue doesn't mark as Iceberg.
        except NoSuchIcebergTableError, NoSuchPropertyException:
            raise NotFoundError("This is not an Iceberg table") from None
        except NoSuchTableError:
            raise NotFoundError("There is no such table") from None


def _open_at_path(source: PathSource) -> OpenTable:
    location = rules().resolve(source.path).rstrip("/")
    if find_format(location) == "delta":
        return _examine("delta", lambda: open_delta(location), report_delta)
    opened = _examine("iceberg", lambda: open_iceberg(location), report_iceberg)
    report = opened.report
    if report.result != "unreadable" and not location.endswith(".metadata.json"):
        report.result = "limited"
        report.problems.append(
            "It was opened without a catalog, so the newest metadata file is taken as the current "
            "one. If a catalog has this table, add it from there"
        )
    return opened


async def open_table(source: CatalogSource | PathSource) -> OpenTable:
    """Open a table and find out whether it can be read.

    Raises:
        ConnectionFailedError: The catalog or storage can't be used.
        NotFoundError: There is no such table.
    """
    if isinstance(source, CatalogSource):
        return await call(f"Table in {source.catalog}", lambda: _open_in_catalog(source))
    return await call("Table at a path", lambda: _open_at_path(source))


async def check_table(source: CatalogSource | PathSource) -> TableReport:
    """Report whether a table can be read. Raises the same errors as ``open_table``."""
    return (await open_table(source)).report
