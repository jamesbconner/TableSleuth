"""Decides whether a query may run.

DuckDB's own limits are not enough: with them, a query can still write files next to the tables.
Looking for ``SELECT`` is not enough either, because ``WITH d AS (DELETE …) SELECT …`` is one. So
the query is parsed, and every part of it must be known here.
"""

import json
import re
from collections.abc import Collection, Iterator
from typing import Any, Final

import duckdb

from tablesleuth.services.connections import ConnectionFailedError
from tablesleuth.services.console.functions import FUNCTIONS, TABLE_FUNCTIONS

# The kinds of expression that DuckDB's parser gives. PARAMETER is missing, as there are no values.
_EXPRESSIONS: Final = """
    BETWEEN CASE CAST COLLATE COLUMN_REF COMPARISON CONJUNCTION CONSTANT FUNCTION LAMBDA OPERATOR
    POSITIONAL_REFERENCE STAR SUBQUERY TYPE WINDOW
"""
# All else that has a type: queries, what they read from, and how they sort and limit.
_PARTS: Final = """
    SELECT_NODE SET_OPERATION_NODE RECURSIVE_CTE_NODE BASE_TABLE EMPTY EXPRESSION_LIST JOIN
    SHOW_REF SUBQUERY TABLE_FUNCTION DISTINCT_MODIFIER LIMIT_MODIFIER LIMIT_PERCENT_MODIFIER
    ORDER_MODIFIER ASCENDING DESCENDING ORDER_DEFAULT
"""
_PLAIN_NAME: Final = re.compile(r"\w+")

_ONLY_SELECT: Final = "Only SELECT is allowed here, without PIVOT or EXPLAIN"


class RefusedError(ConnectionFailedError):
    """The query may not run. The message says why, and is safe to show."""


def _objects(part: Any) -> Iterator[dict[str, Any]]:
    """Return every object in a parsed query."""
    waiting = [part]
    while waiting:
        found = waiting.pop()
        if isinstance(found, dict):
            yield found
            waiting.extend(found.values())
        elif isinstance(found, list):
            waiting.extend(found)


def _parse(connection: duckdb.DuckDBPyConnection, text: str) -> dict[str, Any]:
    try:
        [(answer,)] = connection.execute(
            "SELECT json_serialize_sql(CAST(? AS VARCHAR))", [text]
        ).fetchall()
        parsed: dict[str, Any] = json.loads(answer)
    except duckdb.Error, RecursionError:
        raise RefusedError("DuckDB can't take this query apart, so it can't be checked") from None
    if parsed["error"]:
        if "Only SELECT" in parsed["error_message"]:
            raise RefusedError(_ONLY_SELECT)
        first = str(parsed["error_message"]).strip().splitlines()[0]
        raise RefusedError(f"This is not a query that DuckDB knows: {first}")
    if len(parsed["statements"]) != 1:
        raise RefusedError("Only one query can run at a time")
    return parsed


def _names_within(connection: duckdb.DuckDBPyConnection, parsed: dict[str, Any]) -> set[str]:
    """Return the names that a query gives to its own parts, with WITH.

    Such a name only counts inside its own part. Elsewhere it would mean a file or one of DuckDB's
    views, so it may not be the name of one.
    """
    names = {
        str(each["key"]).lower()
        for found in _objects(parsed)
        for each in (found.get("cte_map") or {}).get("map", [])
    } | {str(found["cte_name"]).lower() for found in _objects(parsed) if "cte_name" in found}
    own = {
        name for (name,) in connection.execute("SELECT view_name FROM duckdb_views()").fetchall()
    }
    for name in names:
        if not _PLAIN_NAME.fullmatch(name) or name in own:
            raise RefusedError(f'The name "{name}" can\'t be used with WITH')
    return names


def _check_table(part: dict[str, Any], names: Collection[str]) -> None:
    path = part["qualified_name"]["path"]
    if len(path) != 1 or str(path[0]).lower() not in names:
        shown = ".".join(map(str, path))
        raise RefusedError(f'"{shown}" is not one of the tables that you chose')


def _check_part(part: dict[str, Any], names: Collection[str]) -> None:
    kind = part["type"]
    known, name = (_EXPRESSIONS, part["class"]) if "class" in part else (_PARTS, kind)
    if name not in known.split():
        raise RefusedError(f"This kind of SQL is not allowed here: {name}")
    if name == "BASE_TABLE":
        _check_table(part, names)
    # Without a query, it lists the tables or settings of DuckDB itself.
    if name == "SHOW_REF" and part["query"] is None:
        raise RefusedError("SHOW is not allowed here")
    if name == "TABLE_FUNCTION" and part["function"]["function_name"].lower() not in (
        TABLE_FUNCTIONS
    ):
        raise RefusedError(f"{part['function']['function_name']}() can't be read as a table here")


def _check_tree(
    connection: duckdb.DuckDBPyConnection, parsed: dict[str, Any], tables: Collection[str]
) -> None:
    names = {name.lower() for name in tables} | _names_within(connection, parsed)
    for part in _objects(parsed["statements"]):
        if isinstance(part.get("type"), str):
            _check_part(part, names)
        name = part.get("function_name")
        if name is not None and str(name).lower() not in FUNCTIONS | TABLE_FUNCTIONS:
            raise RefusedError(f"The function {name}() is not allowed here")


def check_with(connection: duckdb.DuckDBPyConnection, text: str, tables: Collection[str]) -> str:
    """Do what ``check`` does, with a connection that is only used for this."""
    parsed = _parse(connection, text)
    _check_tree(connection, parsed, tables)
    [(written,)] = connection.execute(
        "SELECT json_deserialize_sql(CAST(? AS JSON))", [json.dumps(parsed)]
    ).fetchall()
    # Writing it again could change it, so what will run is checked too.
    _check_tree(connection, _parse(connection, written), tables)
    return str(written).rstrip("; \n")


def check(text: str, tables: Collection[str]) -> str:
    """Return the query as DuckDB writes what was checked. That is what has to run, not the text.

    Args:
        text: What the user wrote.
        tables: The names that stand for tables.

    Raises:
        RefusedError: Something in it is not known to be harmless.
    """
    with duckdb.connect(config={"enable_external_access": False}) as connection:
        return check_with(connection, text, tables)
