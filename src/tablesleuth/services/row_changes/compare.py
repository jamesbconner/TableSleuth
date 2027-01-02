"""Compares the rows of two versions of a table with DuckDB.

Rows are compared by a hash of 64 bits, because keeping them would need far more memory. Even for
ten million rows that are different, two with the same hash are less likely than a broken disk.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

import duckdb

from tablesleuth.schemas.row_changes import ChangedRow, ColumnChanges, RowChanges
from tablesleuth.schemas.samples import SampleColumn
from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.queries import (
    Report,
    Scan,
    can_show,
    is_simple,
    quote,
    quote_name,
    shorten,
    written_out,
)

ROWS: Final = 50
COLUMNS: Final = 500
STEPS: Final = 3

_SORTED_BY: Final = 5
_BEFORE: Final = -1
_AFTER: Final = 1


@dataclass(frozen=True)
class Side:
    """One of the two versions."""

    scan: Scan
    # The files to read, by the names that DuckDB should have for them. None means all of them.
    files: list[str] | None


@dataclass(frozen=True)
class _Column:
    """A column that both versions have."""

    name: str
    type: str
    # Its name here, which can't be one that the queries use themselves.
    alias: str

    @property
    def hash(self) -> str:
        """The SQL for a number that is the same only for the same value."""
        if is_simple(self.type):
            return f"hash({self.alias})"
        # DuckDB's hash doesn't tell [[1], [2]] from [[1, 2]], or an empty list from none.
        text = f"CAST({self.alias} AS VARCHAR)"
        if "VARIANT" in self.type:
            # Its text doesn't tell 1 from "1".
            return f"hash({text}, CAST(to_json({self.alias}) AS VARCHAR))"
        return f"hash({text})"

    @property
    def text(self) -> str:
        """The SQL that shows a value."""
        return shorten(self.alias) if can_show(self.type) else "NULL"


def _names(connection: duckdb.DuckDBPyConnection, scan: Scan) -> list[str]:
    described = connection.execute(
        f"DESCRIBE SELECT * FROM {scan.function}",  # nosec B608
        scan.arguments,
    ).fetchall()
    return [str(row[0]) for row in described]


def _has_all(connection: duckdb.DuckDBPyConnection, side: Side, names: Sequence[str]) -> bool:
    """Tell whether DuckDB finds each file by its name. Otherwise rows would be missing."""
    if side.files is None or "filename" in {name.lower() for name in names}:
        return False
    if not side.files:
        return True
    found = connection.execute(
        f"SELECT DISTINCT filename FROM {side.scan.function} "  # nosec B608
        f"WHERE filename IN ({', '.join(map(quote, side.files))})",
        side.scan.arguments,
    ).fetchall()
    return len(found) == len(side.files)


def _open_both(
    connection: duckdb.DuckDBPyConnection, sides: tuple[Side, Side]
) -> tuple[list[_Column], list[str], bool]:
    """Make a view with the rows of both versions.

    Returns:
        The columns that both have, the names of the others, and whether every file is read.
    """
    old, new = (_names(connection, side.scan) for side in sides)
    both = [name for name in new if name in old]
    if not both:
        raise ConnectionFailedError("These versions have no column in common")
    some = _has_all(connection, sides[0], old) and _has_all(connection, sides[1], new)
    aliases = [f"c{number}" for number in range(len(both))]
    wanted = ", ".join(
        f"{quote_name(name)} AS {alias}" for name, alias in zip(both, aliases, strict=True)
    )
    parts = []
    for number, side in zip((_BEFORE, _AFTER), sides, strict=True):
        files = f"filename IN ({', '.join(map(quote, side.files or ['']))})" if some else "true"
        parts.append(
            f"SELECT {number} AS side, {wanted} "  # nosec B608
            f"FROM {written_out(side.scan)} WHERE {files}"
        )
    connection.execute(f"CREATE TEMP VIEW both_versions AS {' UNION ALL '.join(parts)}")
    types = connection.execute("DESCRIBE both_versions").fetchall()[1:]
    columns = [
        _Column(name, str(row[1]), alias)
        for name, alias, row in zip(both, aliases, types, strict=True)
    ]
    return columns, [name for name in (*old, *new) if name not in both], not some


def _hash(columns: Sequence[_Column]) -> str:
    return f"hash({', '.join(column.hash for column in columns)})"


def _find_different(
    connection: duckdb.DuckDBPyConnection, columns: Sequence[_Column], key: Sequence[_Column]
) -> None:
    """Make a table that has each row that differs, by its hash, and how often it was added."""
    row = _hash(columns)
    # Counts and bits, because a sum would need more memory for each row.
    if not key:
        connection.execute(
            "CREATE TEMP TABLE different AS "  # nosec B608
            "SELECT id, count(is_after) - count(is_before) AS added, false AS is_changed FROM ("
            f"SELECT {row} AS id, nullif(side = {_AFTER}, false) AS is_after, "
            f"nullif(side = {_BEFORE}, false) AS is_before FROM both_versions"
            ") GROUP BY id HAVING count(is_after) <> count(is_before)"
        )
        return
    connection.execute(
        "CREATE TEMP TABLE different AS "  # nosec B608
        "SELECT id, CASE bit_or(bit) WHEN 1 THEN -1 WHEN 2 THEN 1 ELSE 0 END AS added, "
        "bit_or(bit) = 3 AS is_changed, count(*) > bit_count(bit_or(bit)) AS is_double FROM ("
        f"SELECT {_hash(key)} AS id, {row} AS row, "
        f"CAST(if(side = {_BEFORE}, 1, 2) AS UTINYINT) AS bit FROM both_versions"
        ") GROUP BY id HAVING count(*) <> 2 OR bit_or(bit) <> 3 OR bit_xor(row) <> 0"
    )
    if connection.execute("SELECT 1 FROM different WHERE is_double LIMIT 1").fetchone():
        raise ConnectionFailedError(
            "Several rows have the same values in the columns that should identify one. "
            "Choose others, or none"
        )


def _count_columns(
    connection: duckdb.DuckDBPyConnection, columns: Sequence[_Column], key: Sequence[_Column]
) -> list[ColumnChanges]:
    """Count the changed rows that have another value, for each column."""
    parts = ", ".join(f"bit_xor({each.hash}) AS {each.alias}" for each in columns)
    counts = ", ".join(f"count(*) FILTER ({each.alias} <> 0)" for each in columns)
    [found] = connection.execute(
        f"SELECT {counts} FROM (SELECT {parts} FROM both_versions "  # nosec B608
        f"WHERE {_hash(key)} IN (SELECT id FROM different WHERE is_changed) "
        f"GROUP BY {_hash(key)})"
    ).fetchall()
    return [
        ColumnChanges(name=each.name, rows=rows)
        for each, rows in zip(columns, found, strict=True)
        if rows
    ]


def _read_some(
    connection: duckdb.DuckDBPyConnection, columns: Sequence[_Column], identity: Sequence[_Column]
) -> list[tuple[Any, ...]]:
    """Read a few rows of each kind: the kind, then each column before, after and if it changed."""
    # More columns would hardly change the order. Values with others inside can't all be sorted.
    order = [f"first({each.alias})" for each in identity if is_simple(each.type)][:_SORTED_BY]
    connection.execute(
        "CREATE TEMP TABLE chosen AS "  # nosec B608
        "SELECT id, if(is_changed, 'changed', if(added > 0, 'added', 'removed')) AS kind "
        f"FROM different QUALIFY row_number() OVER (PARTITION BY kind ORDER BY id) <= {ROWS}"
    )
    values = ", ".join(
        f"first({each.text}) FILTER (side = {_BEFORE}), "
        f"first({each.text}) FILTER (side = {_AFTER}), bit_xor({each.hash}) <> 0"
        for each in columns
    )
    return connection.execute(
        f"SELECT kind, {values} FROM "  # nosec B608
        f"(SELECT *, {_hash(identity)} AS id FROM both_versions) JOIN chosen USING (id) "
        f"GROUP BY id, kind ORDER BY {', '.join([*order, 'id'])}"
    ).fetchall()


def _wanted(columns: Sequence[_Column], key: Sequence[str]) -> list[_Column]:
    by_name = {column.name: column for column in columns}
    if missing := [name for name in key if name not in by_name]:
        raise ConnectionFailedError(f"One of the versions has no column {missing[0]}")
    return [by_name[name] for name in key]


def compare(
    connection: duckdb.DuckDBPyConnection,
    before: Side,
    after: Side,
    key: Sequence[str],
    report: Report,
) -> RowChanges:
    """Find the rows that only one of two versions has.

    Args:
        connection: Can read both.
        before: The first version.
        after: The second version.
        key: Names of the columns that identify a row. Without any, no row counts as changed.
        report: Told after each step.

    Raises:
        ConnectionFailedError: The columns can't be compared, or don't identify a row.
    """
    try:
        columns, others, every_file = _open_both(connection, (before, after))
    except duckdb.BinderException:
        raise ConnectionFailedError(
            "A column has types in these versions that can't be compared"
        ) from None
    identity = _wanted(columns, key)
    _find_different(connection, columns, identity)
    report(1, STEPS)
    [(added, removed, changed)] = connection.execute(
        "SELECT CAST(coalesce(sum(added) FILTER (added > 0), 0) AS BIGINT), "
        "CAST(coalesce(-sum(added) FILTER (added < 0), 0) AS BIGINT), count(*) FILTER (is_changed) "
        "FROM different"
    ).fetchall()
    counts = _count_columns(connection, columns, identity) if changed else []
    report(2, STEPS)
    shown = columns[:COLUMNS]
    some = _read_some(connection, shown, identity or columns) if added + removed + changed else []
    report(STEPS, STEPS)
    rows = {
        kind: [list(row[1:]) for row in some if row[0] == kind]
        for kind in ("added", "removed", "changed")
    }
    return RowChanges(
        added=added,
        removed=removed,
        changed=changed if key else None,
        key=list(key),
        columns=[
            SampleColumn(name=each.name, type=each.type, can_show=can_show(each.type))
            for each in shown
        ],
        more_columns=len(columns) - len(shown),
        not_compared=others,
        added_rows=[row[1::3] for row in rows["added"]],
        removed_rows=[row[0::3] for row in rows["removed"]],
        changed_rows=[
            ChangedRow(
                before=row[0::3],
                after=row[1::3],
                changed=[number for number, is_changed in enumerate(row[2::3]) if is_changed],
            )
            for row in rows["changed"]
        ],
        changed_columns=counts,
        every_file=every_file,
        read_at=datetime.now(UTC),
    )
