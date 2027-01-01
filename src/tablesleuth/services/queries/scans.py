"""Tells DuckDB how to read a table or file."""

import re
from typing import Final

from pyiceberg.table import Table

from tablesleuth.schemas.tables import CatalogSource
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.connections.catalogs import open_reader
from tablesleuth.services.queries.duck import Scan
from tablesleuth.services.storage import rules
from tablesleuth.services.tables import OpenDelta

_METADATA: Final = re.compile(r"(?P<folder>.+)/metadata/(?P<version>[^/]+)\.metadata\.json")


def scan_table(table: Table | OpenDelta, snapshot_id: str) -> Scan:
    """Return how to read one version of a table."""
    version = int(snapshot_id)
    if isinstance(table, OpenDelta):
        return Scan(
            "delta_scan(?, version = ?)",
            [table.location, version],
            table.location,
            table.properties,
        )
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
