# Tests

    uv run pytest                      # everything
    uv run pytest tests/parquet -v     # one folder

| Folder | Contents |
|---|---|
| `api/` | Endpoints, the API key, and requests from other websites |
| `connections/` | AWS and catalogs |
| `tables/`, `storage/` | Opening tables, and which places may be read |
| `parquet/` | Parquet files and folders |
| `findings/` | The rules that find problems |
| `queries/`, `console/` | DuckDB, and the check of SQL |
| `smoke/` | A task in the running application, used by CI |
| `db/` | Everything that needs PostgreSQL. Skipped without `TEST_DATABASE_URL` |
| `unit/` | Single functions |
| `load/` | Not run by pytest. `make.py load-test` and `failure-test` use it |
| `fixtures/tables/` | Tables written by Spark, with expected answers. See its README |
| `test_architecture.py` | Which part may import which |
