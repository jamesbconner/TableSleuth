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

TableSleuth can only read what you give it. `config/` holds your Iceberg catalogs, and `.env` names a
folder with local tables and your AWS profile. The containers can't change any of them.

The SQL page is off at first. `SQL_CONSOLE=true` in `.env` turns it on, and then anyone who can open
the app can run a `SELECT` on tables from the library. TableSleuth refuses everything that it doesn't
know to be harmless. Still, use an AWS profile that may only read, so that a mistake in that check
could change nothing. `AWS_PROFILE` in `.env` chooses it.

Programs can also use the API directly, on port 8193. `TABLESLEUTH_API_KEY` in `.env` makes them send
a key. It doesn't protect the web app, which adds the key by itself.

`docker compose down` stops it and keeps the data.

### Opening it to other computers

Everyone who can open TableSleuth can use all of it, including your AWS profile. So put it behind
something that asks people to sign in, such as a reverse proxy, and add the name that they open to
`ALLOWED_HOSTS` in `.env`. TableSleuth then refuses to start with the default database password. If the
database exists already, change its password before the one in `.env`:

    docker compose exec postgres psql -U tablesleuth -c "ALTER USER tablesleuth PASSWORD 'NEW ONE'"

Use letters and digits only, because the password becomes part of an address.

### Backup

    uv run python make.py backup
    uv run python make.py restore backups/FILE

The first command copies the database of the running application to a file in `backups/`: your library,
and everything that inspections found. Your tables aren't part of it, and neither are `.env` and
`config/`. Restoring replaces everything in the application, after saving what was there. A backup from
an older version is brought up to date.

Records of finished tasks are removed after 90 days, or after `TASKS_KEPT_DAYS` in `.env`. What
inspections found stays.

## What is here

| Path | Contents |
|---|---|
| `frontend/` | The React app, served by nginx |
| `src/tablesleuth/main.py`, `api/` | The FastAPI application |
| `src/tablesleuth/workers/` | Background tasks, run by Celery |
| `src/tablesleuth/db/`, `alembic/` | PostgreSQL tables and migrations |
| `src/tablesleuth/services/` | Parquet, Iceberg and Delta analysis, file discovery, S3 and local storage |
| `tests/fixtures/tables/` | Iceberg and Delta test tables, with the answers Spark gave for them |
| `PRODUCT.md`, `DESIGN.md` | What TableSleuth is for, and how it looks |
| `config/` | Your catalogs. Ignored by Git |
| `docs/decisions/` | Design decisions and the evidence behind them |
| `make.py` | Development commands |
| `tasks/todo.md` | Progress on 1.0 |

## Development

Needs [uv](https://docs.astral.sh/uv/) and Node 26.

    uv sync --extra dev
    npm ci --prefix frontend
    uv run python make.py check

The first command also installs the uv version that this project uses. If yours is another one,
activate `.venv` to use it.

`uv run python make.py` lists the other commands. After changing what the API returns, run
`generate-types`, so that the frontend knows about it.

The tests in `tests/db` need PostgreSQL, and are skipped without it. To run them against the one in
`docker compose`:

    uv run python make.py test-db
    export TEST_DATABASE_URL=postgresql+asyncpg://tablesleuth:tablesleuth_dev_password@127.0.0.1:5434/tablesleuth_test
    uv run pytest tests/db

`npm run dev` in `frontend/` serves the frontend at http://localhost:5174 and reloads it as files change. It uses the API from `docker compose`.

After changing the backend, `uv run python make.py up` restarts what changed.

Two slower tests aren't part of the checks. They start a second copy of the application in Docker, and
remove it afterwards:

    uv run python make.py load-test       # tables with 100,000 files
    uv run python make.py failure-test    # stops the worker, Redis and PostgreSQL during tasks

See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow. Licensed under [Apache 2.0](LICENSE).
