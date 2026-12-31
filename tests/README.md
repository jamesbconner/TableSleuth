# Tests

    uv run pytest                      # everything
    uv run pytest tests/iceberg -v     # one folder

| Folder | Contents |
|---|---|
| `unit/` | Single components: adapters, services, models, utilities |
| `parquet/` | Parquet files and folders |
| `delta/`, `iceberg/` | Tests for one table format |
| `property/` | Hypothesis tests for Delta and file analysis |
| `fixtures/tables/` | Tables written by Spark, with expected answers; see its README |
