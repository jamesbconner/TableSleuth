"""Commands for Amazon Athena, and how they differ from those for Spark.

Everything here is from AWS's documentation of OPTIMIZE, VACUUM and the properties of tables.
"""

import re
from dataclasses import dataclass
from typing import Final

from tablesleuth.schemas.tables import CatalogSource, PathSource

# AWS doesn't say how OPTIMIZE wants other names to be quoted.
_PLAIN: Final = re.compile(r"[a-z][a-z0-9_]*")
# Athena doesn't work on tables of other versions.
_VERSION: Final = "2"


@dataclass(frozen=True)
class AthenaCommand:
    """A command, and what someone who knows the one for Spark doesn't expect."""

    text: str
    note: str


@dataclass(frozen=True)
class AthenaCommands:
    """Commands that name the table. None where Athena can't be used, or its name isn't clear."""

    compact: AthenaCommand | None = None
    compact_deletes: AthenaCommand | None = None
    expire: AthenaCommand | None = None


def athena_commands(
    source: CatalogSource | PathSource, format_version: str | None, *, in_glue: bool
) -> AthenaCommands:
    """Return the commands for an Iceberg table.

    Args:
        source: Where the table is.
        format_version: Of Iceberg's format.
        in_glue: Whether its catalog is AWS Glue, the only one in which Athena finds such tables.
    """
    if not in_glue or format_version != _VERSION or not isinstance(source, CatalogSource):
        return AthenaCommands()
    parts = [*source.namespace, source.table]
    if not all(_PLAIN.fullmatch(part) for part in parts):
        return AthenaCommands()
    name = ".".join(parts)
    optimize = f"OPTIMIZE {name} REWRITE DATA USING BIN_PACK"
    return AthenaCommands(
        compact=AthenaCommand(
            optimize,
            "Athena rewrites nothing when fewer than 5 files need it. The table's property "
            "optimize_rewrite_data_file_threshold changes that.",
        ),
        compact_deletes=AthenaCommand(
            optimize,
            "Athena leaves a data file as it is when fewer than 2 delete files are for it. The "
            "table's property optimize_rewrite_delete_file_threshold changes that.",
        ),
        expire=AthenaCommand(
            f"VACUUM {name}",
            "Athena goes by the table's properties vacuum_max_snapshot_age_seconds, which is 5 "
            "days if it isn't set, and vacuum_min_snapshots_to_keep. Unlike the command for "
            "Spark, this also deletes files in the table's folder that don't belong to it and are "
            "older than that. Without the permission s3:DeleteObject it succeeds, but deletes no "
            "files.",
        ),
    )
