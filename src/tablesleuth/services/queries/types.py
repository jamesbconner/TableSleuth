"""What can be done with DuckDB's types."""

import re
from decimal import Decimal, InvalidOperation
from typing import Final

import duckdb

from tablesleuth.services.connections import ConnectionFailedError

WHOLE: Final = re.compile(r"U?(TINY|SMALL|BIG|HUGE)INT|U?INTEGER")
NUMBER: Final = re.compile(rf"{WHOLE.pattern}|FLOAT|DOUBLE|DECIMAL\(\d+,\d+\)")
TIME: Final = re.compile(r"DATE|TIMESTAMP(_S|_MS|_NS| WITH TIME ZONE| WITHOUT TIME ZONE)?")
_OTHER: Final = re.compile(
    r"VARCHAR|BOOLEAN|UUID|BLOB|TIME( WITH TIME ZONE)?|ENUM\(.*\)", re.DOTALL
)


def is_simple(kind: str) -> bool:
    """Return whether values of a type can be compared, and have no others inside."""
    return any(each.fullmatch(kind) for each in (NUMBER, TIME, _OTHER))


def can_show(kind: str) -> bool:
    """Return whether values of a type can be shown as text."""
    # No test table has geometry, because PyIceberg can't open the ones that Spark writes. The
    # type can also be inside another one.
    return "GEOMETRY" not in kind and "GEOGRAPHY" not in kind


def check_value(connection: duckdb.DuckDBPyConnection, kind: str, value: str) -> None:
    """Refuse a value that DuckDB would round, or can't read as this type.

    Raises:
        ConnectionFailedError: It is one of those.
    """
    [found] = connection.execute(
        f"SELECT CAST(TRY_CAST(? AS {kind}) AS VARCHAR), "  # nosec B608
        "TRY_CAST(? AS DATE) = TRY_CAST(? AS TIMESTAMP)",
        [value] * 3,
    ).fetchall()
    text, is_day = found
    same = text is not None and (kind != "DATE" or bool(is_day))
    if same and NUMBER.fullmatch(kind) and kind not in ("FLOAT", "DOUBLE"):
        try:
            same = Decimal(value.strip()) == Decimal(text)
        except InvalidOperation:
            same = False
    if not same:
        raise ConnectionFailedError(f"The value is not one that a {kind} column can have")
