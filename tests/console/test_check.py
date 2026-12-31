"""Checks which queries are refused. This is what keeps the console from changing anything."""

import re

import duckdb
import pytest

from tablesleuth.services.console import RefusedError, check
from tablesleuth.services.console.check import check_with
from tablesleuth.services.console.functions import FUNCTIONS, TABLE_FUNCTIONS

TABLES = ["orders", "Items"]

# Each with a part of the reason, so that a query is not refused only for a typing mistake.
REFUSED = {
    # Writes files, or changes something. All of these work with DuckDB's own limits.
    "COPY (SELECT 1) TO '/tables/x.parquet'": "Only SELECT",
    "COPY orders TO 's3://lake/x.parquet'": "Only SELECT",
    "EXPORT DATABASE '/tables/x'": "Only SELECT",
    "ATTACH '/tables/x.db' AS x": "Only SELECT",
    "CREATE TABLE x AS SELECT 1": "Only SELECT",
    "DROP VIEW orders": "Only SELECT",
    "DELETE FROM orders": "Only SELECT",
    "INSERT INTO orders VALUES (1)": "Only SELECT",
    "UPDATE orders SET id = 1": "Only SELECT",
    "MERGE INTO orders USING items ON true WHEN MATCHED THEN DELETE": "Only SELECT",
    "INSTALL spatial": "Only SELECT",
    "LOAD spatial": "Only SELECT",
    "SET memory_limit = '90GB'": "Only SELECT",
    "RESET allowed_directories": "Only SELECT",
    "PRAGMA enable_profiling": "Only SELECT",
    "CALL iceberg_expire_snapshots('x')": "Only SELECT",
    "CREATE SECRET (TYPE s3)": "Only SELECT",
    "EXPLAIN ANALYZE SELECT 1": "Only SELECT",
    "PIVOT orders ON id": "Only SELECT",
    # These count as a SELECT.
    "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d": "DELETE_QUERY_NODE",
    "WITH d AS (INSERT INTO orders VALUES (1) RETURNING *) SELECT * FROM d": "INSERT_QUERY_NODE",
    "WITH d AS (UPDATE orders SET id = 1 RETURNING *) SELECT * FROM d": "UPDATE_QUERY_NODE",
    "SELECT * FROM (WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d)": "DELETE",
    "SELECT * FROM iceberg_expire_snapshots('orders')": "iceberg_expire_snapshots",
    "SELECT * FROM iceberg_rewrite_data_files('orders')": "iceberg_rewrite_data_files",
    "SELECT write_blob('/tables/x', 'y'::BLOB)": "write_blob",
    "SELECT write_log('x')": "write_log",
    "SELECT nextval('x')": "nextval",
    # Several at once.
    "SELECT 1; DROP VIEW orders": "Only SELECT",
    "SELECT 1; SELECT 2": "one query",
    "": "one query",
    "-- nothing": "one query",
    # Reads something other than the tables.
    "SELECT * FROM '/tables/x.parquet'": "not one of the tables",
    "SELECT * FROM 's3://lake/x.parquet'": "not one of the tables",
    'SELECT * FROM "/etc/passwd"': "not one of the tables",
    "SELECT * FROM secrets": "not one of the tables",
    "SELECT * FROM x.orders": "not one of the tables",
    "SELECT * FROM main.orders": "not one of the tables",
    "SELECT * FROM information_schema.tables": "not one of the tables",
    "SELECT * FROM sqlite_master": "not one of the tables",
    "SELECT id FROM orders WHERE id IN (SELECT a FROM 's3://b/k.csv')": "not one of the tables",
    "SELECT id FROM orders ORDER BY (SELECT a FROM 's3://b/k.csv')": "not one of the tables",
    "SELECT id FROM orders LIMIT (SELECT a FROM 's3://b/k.csv')": "not one of the tables",
    "SELECT sum(id) FILTER (id > (SELECT a FROM 'k.csv')) FROM orders": "not one of the tables",
    "SELECT * FROM orders JOIN items ON (SELECT a FROM 'k.csv')": "not one of the tables",
    "SELECT * FROM orders UNION SELECT * FROM 'k.csv'": "not one of the tables",
    "SELECT rank() OVER (ORDER BY (SELECT a FROM 'k.csv')) FROM orders": "not one of the tables",
    "DESCRIBE 's3://lake/x.parquet'": "not one of the tables",
    "SUMMARIZE 's3://lake/x.parquet'": "not one of the tables",
    "SELECT * FROM read_parquet('x')": "read_parquet",
    "SELECT * FROM parquet_metadata('x')": "parquet_metadata",
    "SELECT * FROM iceberg_scan('x')": "iceberg_scan",
    "SELECT * FROM delta_scan('x')": "delta_scan",
    "SELECT * FROM glob('*')": "glob",
    "SELECT * FROM duckdb_secrets()": "duckdb_secrets",
    "SELECT * FROM duckdb_settings()": "duckdb_settings",
    "SELECT current_setting('extension_directory')": "current_setting",
    "SELECT CURRENT_SETTING('extension_directory')": "current_setting",
    "SELECT main.current_setting('extension_directory')": "current_setting",
    "SELECT 'extension_directory'.current_setting()": "current_setting",
    "SELECT getenv('AWS_SECRET_ACCESS_KEY')": "getenv",
    "SELECT getvariable('x')": "getvariable",
    "SELECT id, (SELECT content FROM read_text('x')) FROM orders": "read_text",
    "SHOW TABLES": "SHOW",
    "SHOW ALL TABLES": "SHOW",
    "DESCRIBE": "SHOW",
    # Runs SQL that is hidden in a text.
    "SELECT * FROM query('DROP VIEW orders')": "query",
    "SELECT * FROM query_table('x')": "query_table",
    "SELECT * FROM json_execute_serialized_sql('{}')": "json_execute_serialized_sql",
    "SELECT json_serialize_plan('SELECT 1')": "json_serialize_plan",
    # A name from WITH has another meaning outside of its own part.
    'SELECT * FROM (WITH "k.csv" AS (SELECT 1) SELECT 1), "k.csv"': "can't be used with WITH",
    "SELECT * FROM (WITH sqlite_master AS (SELECT 1) SELECT 1), sqlite_master": "with WITH",
    "SELECT * FROM (WITH SQLite_Master AS (SELECT 1) SELECT 1), sqlite_master": "with WITH",
    # Others.
    "SELECT ?": "PARAMETER",
    "SELECT $name": "PARAMETER",
    "SELECT sleep_ms(1000)": "sleep_ms",
    "SELECT * FORM orders": "not a query that DuckDB knows",
}

ACCEPTED = [
    "SELECT * FROM orders",
    "select * from ORDERS join items using (id) order by id desc nulls last limit 5 offset 2",
    'SELECT "id" FROM "orders" -- with a comment; and more',
    "SELECT 1;",
    "FROM orders",
    "TABLE orders",
    "VALUES (1, 'a'), (2, 'b')",
    "WITH a AS (SELECT 1 AS x), b AS MATERIALIZED (SELECT * FROM a) SELECT * FROM b",
    "WITH RECURSIVE t AS (SELECT 1 n UNION ALL SELECT n + 1 FROM t WHERE n < 5) SELECT * FROM t",
    "SELECT id, count(*) FROM orders GROUP BY ALL HAVING count(*) > 1",
    "SELECT id, sum(id) FROM orders GROUP BY ROLLUP (id)",
    "SELECT count(*) FILTER (id > 1), quantile_cont(id, 0.5) FROM orders",
    "SELECT rank() OVER w, lag(id) OVER w FROM orders WINDOW w AS (PARTITION BY id ORDER BY id)",
    "SELECT * FROM orders QUALIFY row_number() OVER (ORDER BY id) = 1",
    "SELECT * EXCLUDE (id) REPLACE (upper(category) AS category) FROM orders",
    "SELECT COLUMNS('i.*') FROM orders",
    "SELECT * FROM orders EXCEPT SELECT * FROM items",
    "SELECT * FROM orders ANTI JOIN items USING (id)",
    "SELECT * FROM orders WHERE EXISTS (SELECT 1 FROM items WHERE items.id = orders.id)",
    "SELECT * FROM orders WHERE id NOT IN (1, 2) AND category LIKE 'a%' OR category IS NULL",
    "SELECT * FROM orders WHERE category NOT ILIKE 'a$%' ESCAPE '$' AND category SIMILAR TO 'b+'",
    "SELECT CASE WHEN id = 1 THEN 'a' ELSE 'b' END, id::VARCHAR, TRY_CAST('x' AS INT) FROM orders",
    "SELECT DATE '2026-01-01' + INTERVAL 1 MONTH, extract(year FROM now()), current_date",
    "SELECT [1, 2][1], {'a': 1}.a, MAP {'a': 1}['a'], [x * 2 FOR x IN [1, 2] IF x > 1]",
    "SELECT list_transform([1, 2], lambda x: x + 1), unnest([1, 2])",
    "SELECT '{\"a\": 1}'::JSON ->> '$.a'",
    "SELECT id FROM orders ORDER BY id LIMIT 10%",
    "SELECT DISTINCT ON (category) * FROM orders USING SAMPLE 10",
    "SELECT * FROM range(3) r(n), orders WHERE id = n",
    "DESCRIBE orders",
    "SUMMARIZE orders",
    "SELECT 'COPY orders TO x; DROP TABLE y'",
]


@pytest.mark.parametrize(("query", "reason"), REFUSED.items())
def test_refused(query, reason):
    with pytest.raises(RefusedError, match=re.escape(reason)):
        check(query, TABLES)


@pytest.mark.parametrize("query", ACCEPTED)
def test_accepted_with_the_same_result(query):
    checked = check(query, TABLES)
    with duckdb.connect() as connection:
        for name in TABLES:
            connection.execute(
                f"CREATE TEMP VIEW {name} AS SELECT range AS id, 'a' AS category FROM range(9)"
            )
        written = connection.execute(checked).fetchall()
        original = connection.execute(query).fetchall()
    if "SAMPLE" in query or "now()" in query:
        assert len(written) == len(original)
    else:
        assert sorted(map(repr, written)) == sorted(map(repr, original))


def _all_functions():
    with duckdb.connect() as connection:
        found = connection.execute(
            "SELECT lower(function_name), bool_or(coalesce(has_side_effects, false)) "
            "FROM duckdb_functions() GROUP BY ALL"
        ).fetchall()
    return dict(found)


def test_every_other_function_is_refused():
    """Also those of a later version of DuckDB, which nobody has looked at yet."""
    allowed = FUNCTIONS | TABLE_FUNCTIONS
    others = [name for name in _all_functions() if name not in allowed]
    assert len(others) > 300
    with duckdb.connect() as connection:
        for name in others:
            for query in (f'SELECT "{name}"(1)', f'SELECT * FROM "{name}"(1)'):
                with pytest.raises(RefusedError):
                    check_with(connection, query, TABLES)


def test_the_allowed_functions_exist_and_change_nothing():
    windows = {
        "cume_dist",
        "dense_rank",
        "first_value",
        "lag",
        "last_value",
        "lead",
        "nth_value",
        "ntile",
        "percent_rank",
        "rank",
        "row_number",
    }
    known = _all_functions()
    assert (FUNCTIONS | TABLE_FUNCTIONS) - windows - set(known) == set()
    # These give another value each time, or stop the query. That is what DuckDB means by it.
    harmless = {"error", "gen_random_uuid", "random", "uuid", "uuidv4", "uuidv7"}
    assert {name for name in FUNCTIONS if known.get(name)} <= harmless


def test_very_deep_queries_are_refused():
    with pytest.raises(RefusedError):
        check("SELECT " + "(SELECT " * 5000 + "1" + ")" * 5000, TABLES)
    with pytest.raises(RefusedError):
        check("SELECT " + "+".join(["1"] * 5000), TABLES)
