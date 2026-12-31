"""What programs can do with version 3 of the Iceberg format, by their own documentation.

Nothing here is measured. When something changes, update the entry and ``CHECKED_ON`` together,
after reading every page again.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

CHECKED_ON: Final = date(2026, 12, 31)

Family = Literal["spark", "trino"]

_AWS: Final = (
    "https://docs.aws.amazon.com/prescriptive-guidance/latest/apache-iceberg-on-aws/"
    "table-spec-v3.html"
)


@dataclass(frozen=True)
class KnownEngine:
    """One program."""

    name: str
    support: Literal["yes", "partly", "no"]
    source: str
    since: str | None = None
    limits: tuple[str, ...] = ()
    # Types that it can't read in a table of version 3, though it may in one of version 2.
    unreadable_types: Collection[str] = ()
    reads_equality_deletes: bool = True
    # How its writes look in a table's history.
    family: Family | None = None


ENGINES: Final = (
    KnownEngine(
        "Amazon Athena",
        "no",
        _AWS,
        limits=("It can neither read nor write such a table",),
        family="trino",
    ),
    KnownEngine(
        "Amazon Data Firehose",
        "no",
        _AWS,
        limits=("It only writes to tables of version 2",),
    ),
    KnownEngine(
        "Trino on Amazon EMR",
        "no",
        _AWS,
        limits=("The newest release of EMR has a Trino that is too old for it",),
        family="trino",
    ),
    KnownEngine(
        "Trino",
        "partly",
        "https://trino.io/docs/current/connector/iceberg.html",
        limits=("Its documentation calls this experimental",),
        family="trino",
    ),
    KnownEngine(
        "Amazon Redshift",
        "partly",
        "https://docs.aws.amazon.com/redshift/latest/dg/iceberg-v3-features.html",
        since="Patch 204",
        limits=(
            "Only on Serverless with more than 4 RPU, or on provisioned Graviton clusters",
            "No materialized views",
        ),
        unreadable_types=(
            "struct",
            "list",
            "map",
            "variant",
            "geometry",
            "geography",
            "binary",
            "uuid",
            "time",
            "timestamp_ns",
            "timestamptz_ns",
            "unknown",
        ),
        reads_equality_deletes=False,
    ),
    KnownEngine(
        "Google BigQuery",
        "partly",
        "https://docs.cloud.google.com/bigquery/docs/iceberg-external-tables",
        limits=("A preview that only reads", "No default values and none of the new types"),
    ),
    KnownEngine(
        "PyIceberg",
        "partly",
        "https://github.com/apache/iceberg-python/issues/1551",
        limits=("It can read most of it, but 0.12.0 refuses to write the metadata of version 3",),
    ),
    KnownEngine(
        "Spark on AWS Glue",
        "yes",
        _AWS,
        since="Glue 5.1",
        limits=("The new types and default values need Glue 6.0",),
        family="spark",
    ),
    KnownEngine(
        "Spark on Amazon EMR",
        "yes",
        _AWS,
        since="EMR 7.12",
        limits=("Variant needs EMR 8.0, and the other new types and default values EMR 8.1",),
        family="spark",
    ),
    KnownEngine(
        "Databricks",
        "yes",
        "https://docs.databricks.com/aws/en/iceberg/iceberg-v3",
        since="Runtime 18 LTS",
        limits=("Needs Unity Catalog", "No default values for rows that are already there"),
        family="spark",
    ),
    KnownEngine(
        "Snowflake",
        "yes",
        "https://docs.snowflake.com/en/user-guide/tables-iceberg-v3-specification-support",
    ),
    KnownEngine(
        "DuckDB",
        "yes",
        "https://duckdb.org/docs/2.0/core_extensions/iceberg/writing_to_iceberg.html",
        limits=("As documented for 2.0", "It only writes through a catalog", "No geography type"),
    ),
)
