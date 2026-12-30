# Tests

    uv run pytest                      # everything
    uv run pytest tests/iceberg -v     # one folder

| Folder | Contents |
|---|---|
| `unit/` | Single components: adapters, services, models, utilities |
| `integration/` | Several components together, including Glue and S3 Tables discovery with mocks |
| `delta/`, `iceberg/` | Tests for one table format |
| `property/` | Hypothesis tests for Delta and file analysis |
| `fixtures/tables/` | Tables written by Spark, with expected answers; see its README |

Tests marked `integration` need a real catalog and skip themselves without one.
