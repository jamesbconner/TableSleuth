# TableSleuth

[![CI](https://github.com/jamesbconner/TableSleuth/actions/workflows/ci.yml/badge.svg)](https://github.com/jamesbconner/TableSleuth/actions/workflows/ci.yml)
[![CodeQL](https://github.com/jamesbconner/TableSleuth/actions/workflows/codeql.yml/badge.svg)](https://github.com/jamesbconner/TableSleuth/actions/workflows/codeql.yml)
[![codecov](https://codecov.io/gh/jamesbconner/TableSleuth/graph/badge.svg?token=SXREVJC93E)](https://codecov.io/gh/jamesbconner/TableSleuth)
[![Socket: Active](https://img.shields.io/badge/Socket-Active-brightgreen)](https://socket.dev)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

Forensics for Parquet files, Apache Iceberg tables and Delta Lake tables: what a table is made
of, how it changed, and what is slowing it down.

## Status: 1.0 is being built

Version 1.0 is a web application that runs in Docker, and `main` is where it is being built.
**It can't inspect tables yet.** So far it starts, runs a test task
in the background with live progress, and shows whether its services are connected.

To use TableSleuth today, install 0.6.1, the last version published to PyPI. It has the terminal
and web interfaces, and its documentation is on the
[`release/0.6`](https://github.com/jamesbconner/TableSleuth/tree/release/0.6) branch.

    pip install "tablesleuth[web]==0.6.1"

## Running it

Needs Docker with Compose.

    docker compose up --build

Then open http://localhost:3101. There is no login, so it only accepts connections from the same
computer. The API's own documentation is at http://localhost:3101/api/docs. To change ports or the
database password, copy `.env.example` to `.env` first.

Programs can also use the API directly, on port 8193. `TABLESLEUTH_API_KEY` in `.env` makes them send
a key. It doesn't protect the web app, which adds the key by itself.

`docker compose down` stops it and keeps the data.

## What is here

| Path | Contents |
|---|---|
| `frontend/` | The React app, served by nginx |
| `src/tablesleuth/main.py`, `api/` | The FastAPI application |
| `src/tablesleuth/workers/` | Background tasks, run by Celery |
| `src/tablesleuth/db/`, `alembic/` | PostgreSQL tables and migrations |
| `src/tablesleuth/services/` | Parquet, Iceberg and Delta analysis, file discovery, S3 and local storage |
| `src/tablesleuth/models/` | The data those services return |
| `tests/fixtures/tables/` | Iceberg and Delta test tables, with the answers Spark gave for them |
| `docs/decisions/` | Design decisions and the evidence behind them |
| `resources/examples/` | Scripts that call the analysis code directly |
| `tasks/todo.md` | Progress on 1.0 |

## Development

Needs [uv](https://docs.astral.sh/uv/).

    make install-dev
    make check

The tests in `tests/db` need PostgreSQL, and are skipped without it. To run them against the one in
`docker compose`:

    docker compose exec postgres createdb -U tablesleuth tablesleuth_test
    export TEST_DATABASE_URL=postgresql+asyncpg://tablesleuth:tablesleuth_dev_password@127.0.0.1:5434/tablesleuth_test
    uv run pytest tests/db

For the frontend, `npm ci` and `npm run dev` in `frontend/` serve it at http://localhost:5174 and
reload it as files change. It uses the API from `docker compose`.

After changing the backend, `docker compose up --build --detach` restarts what changed.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow. Licensed under [Apache 2.0](LICENSE).
