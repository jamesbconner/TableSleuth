"""Tells DuckDB how to read a table or file, and turns rows into text."""

import re
from datetime import UTC, datetime
from typing import Final

import duckdb
from pyiceberg.table import Table

from tablesleuth.schemas.samples import Sample, SampleColumn
from tablesleuth.schemas.tables import CatalogSource
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.connections.catalogs import open_reader
from tablesleuth.services.samples.duck import Scan, quote_name
from tablesleuth.services.storage import rules
from tablesleuth.services.tables import OpenDelta

ROWS: Final = 100
COLUMNS: Final = 500
TEXT_LENGTH: Final = 200

_METADATA: Final = re.compile(r"(?P<folder>.+)/metadata/(?P<version>[^/]+)\.metadata\.json")


def scan_table(table: Table | OpenDelta, snapshot_id: str) -> Scan:
    """Return how to read one version of a table."""
    version = int(snapshot_id)
    if isinstance(table, OpenDelta):
        return Scan("delta_scan(?, version = ?)", [table.location, version], table.location)
    location = rules().resolve(table.metadata_location)
    if location.startswith("s3://"):
        return Scan(
            "iceberg_scan(?, snapshot_from_id = ?)",
            [location, version],
            location,
            dict(table.io.properties),
        )
    # A local table can have been written under another path. DuckDB translates that itself, but
    # only when it gets the folder.
    found = _METADATA.fullmatch(location)
    if found is None:
        raise ConnectionFailedError("The metadata of this table is not in its own folder")
    return Scan(
        "iceberg_scan(?, version = ?, snapshot_from_id = ?, allow_moved_paths = true, "
        "version_name_format = '%s%s.metadata.json')",
        [found["folder"], found["version"], version],
        location,
    )


def scan_file(path: str, catalog: str | None, table: CatalogSource | None) -> Scan:
    """Return how to read a Parquet file.

    Args:
        path: As the user or a table names it.
        catalog: Read with this catalog's settings.
        table: Read as this table's files are read.
    """
    location = rules().resolve(path)
    # DuckDB would take these for patterns, and read other files too.
    exact = re.sub(r"[*?\[]", r"[\g<0>]", location)
    # Only the columns that are in the file, and not those in the names of its folders.
    return Scan(
        "read_parquet(?, hive_partitioning = false)",
        [exact],
        location,
        dict(open_reader(catalog, table).properties),
    )


def _can_show(kind: str) -> bool:
    # No test table has geometry, because PyIceberg can't open the ones that Spark writes. The
    # type can also be inside another one.
    return "GEOMETRY" not in kind and "GEOGRAPHY" not in kind


def _as_text(name: str, kind: str) -> str:
    if not _can_show(kind):
        return "NULL"
    text = f"CAST({quote_name(name)} AS VARCHAR)"
    return f"if(length({text}) > {TEXT_LENGTH}, left({text}, {TEXT_LENGTH}) || '…', {text})"


def read_rows(connection: duckdb.DuckDBPyConnection, scan: Scan) -> Sample:
    """Read the first rows that DuckDB finds."""
    # Kept in memory, because asking for the columns first would open the table twice. The
    # function is one of the texts above.
    connection.execute(
        f"CREATE TEMP TABLE found AS SELECT * FROM {scan.function} LIMIT {ROWS}",  # nosec B608
        scan.arguments,
    )
    described = connection.execute("DESCRIBE found").fetchall()
    columns = [(str(name), str(kind)) for name, kind, *_ in described]
    shown = columns[:COLUMNS]
    texts = ", ".join(_as_text(name, kind) for name, kind in shown)
    rows = connection.execute(f"SELECT {texts} FROM found").fetchall()  # nosec B608
    return Sample(
        columns=[
            SampleColumn(name=name, type=kind, can_show=_can_show(kind)) for name, kind in shown
        ],
        more_columns=len(columns) - len(shown),
        rows=[list(row) for row in rows],
        read_at=datetime.now(UTC),
    )
