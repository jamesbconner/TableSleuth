# Setup

All settings are in `.env`, next to `docker-compose.yml`. `.env.example` lists them with their defaults.
After a change, run `docker compose up --detach --wait` again. Git ignores `.env` and everything in
`config/`.

The Status page shows whether the parts of TableSleuth, AWS and each catalog can be reached.

## Tables on your computer

    LOCAL_TABLES_DIR=D:/lake

TableSleuth can read this folder and nothing else on your computer. You can enter paths as you know
them, such as `D:/lake/orders`, or as the containers see them, such as `/tables/orders`.

A table records the paths of its files. If it was written somewhere else, tell TableSleuth where that
place is now:

    PATH_MAPPING=E:/old-lake=/tables;warehouse=/tables

Each entry is the recorded beginning of a path, `=`, and the same folder below `/tables`.

## Tables in AWS

    AWS_CONFIG_DIR=C:/Users/you/.aws
    AWS_PROFILE=tables-read-only

TableSleuth uses the profiles in that folder. Sign in outside of it, for example with `aws sso login`.
It never changes a table, but use a profile that can't either.
[A policy for it](aws-permissions.md) is a starting point.

## Catalogs

Put your catalogs in `config/.pyiceberg.yaml`, in
[PyIceberg's format](https://py.iceberg.apache.org/configuration/). If you use PyIceberg, copy the file
you have.

```yaml
catalog:
  glue:
    type: glue
    client.region: us-east-1

  s3tables:
    type: rest
    uri: https://s3tables.us-east-1.amazonaws.com/iceberg
    warehouse: arn:aws:s3tables:us-east-1:111122223333:bucket/my-table-bucket
    rest.sigv4-enabled: "true"
    rest.signing-name: s3tables
    rest.signing-region: us-east-1

  rest:
    type: rest
    uri: https://catalog.example/api

  local:
    type: sql
    uri: sqlite:////tables/catalog.db
```

The path of a SQLite catalog must be below `LOCAL_TABLES_DIR`, which is `/tables` here. The file is
opened for reading only.

Don't put AWS keys in this file. Temporary ones expire there unnoticed.

Hive tables in Glue have no history to inspect, but their Parquet files can be opened.

## The SQL page

    SQL_CONSOLE=true

This adds a page where you can run a `SELECT` on tables from the library. It is off at first, because
anyone who can open the application can use it. TableSleuth refuses everything that it doesn't know to
be harmless. Still, use an AWS profile that may only read, so that a mistake in that check could change
nothing.

## Memory and speed

| Setting | Default | |
|---|---|---|
| `CELERY_CONCURRENCY` | 2 | Tasks that run at the same time |
| `DUCKDB_MEMORY_LIMIT` | 1GB | For each query that reads rows |
| `DUCKDB_THREADS` | 4 | For each query that reads rows |

An Iceberg or Delta table with 100,000 files was inspected with less than 2 GB of memory.

## Using the API from programs

The API listens on port 8193, and http://localhost:3101/api/docs describes it. `TABLESLEUTH_API_KEY`
makes programs send a key in the `X-API-Key` header. It doesn't protect the web application, which adds
the key by itself.

## Opening it to other computers

Everyone who can open TableSleuth can use all of it, including your AWS profile. So put it behind
something that asks people to sign in, such as a reverse proxy, and add the name that they open to
`ALLOWED_HOSTS`:

    ALLOWED_HOSTS=localhost,127.0.0.1,tables.example.com

TableSleuth then refuses to start with the default database password. If the database exists already,
change its password first, and then `POSTGRES_PASSWORD` in `.env`:

    docker compose exec postgres psql -U tablesleuth -c "ALTER USER tablesleuth PASSWORD 'NEW ONE'"

Use letters and digits only, because the password becomes part of an address.

## Backups

The library, the history and all findings are in PostgreSQL. With Python and
[uv](https://docs.astral.sh/uv/):

    uv run python make.py backup
    uv run python make.py restore backups/FILE

Restoring first saves the current database, and changes nothing if the backup can't be read.

With Docker only, in Bash, which on Windows comes with Git. PowerShell can't redirect files like this:

    docker compose exec -T postgres sh -c 'pg_dump --format=custom --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"' > tablesleuth.dump

These commands restore it. **The second one deletes the current database,** so make a backup of that
one first:

    docker compose stop api worker
    docker compose exec -T postgres sh -c 'dropdb --force -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
    docker compose exec -T postgres sh -c 'pg_restore --no-owner --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < tablesleuth.dump
    docker compose exec -T redis redis-cli FLUSHALL
    docker compose up --detach --wait

A backup from an older version is brought up to date when the application starts. Your tables, `.env`
and `config/` are not in a backup.

## What is kept

| What | How long |
|---|---|
| Library, history, trends, findings, speed tests | Until you remove the table |
| File lists | The 10 newest of each table |
| Records of finished tasks | 90 days, or `TASKS_KEPT_DAYS`. 0 keeps them forever |
| Column profiles | A week. In Redis, so not in a backup |
| Sample rows, and results of the SQL page | An hour. In Redis, so not in a backup |

## Updating

Make a backup, then:

    git fetch --tags
    git switch --detach v1.0.0
    docker compose up --detach --wait

Take the version you want from the [releases](https://github.com/jamesbconner/TableSleuth/releases). The
database is brought up to date by itself. It can't go back to an older version, except with a backup.

`docker compose up --build` makes the images from the source instead of downloading them.

## Removing it

`docker compose down --volumes` also deletes the database. Your tables stay as they are.
