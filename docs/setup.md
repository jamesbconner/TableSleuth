# Setup

All settings are in `.env`, next to `docker-compose.yml`. `.env.example` lists them with their defaults.
After a change, run `docker compose up --detach --wait` again. Git ignores `.env` and everything in
`config/`.

The Status page shows whether the parts of TableSleuth, AWS, the folder with local tables and each catalog
can be reached.

## The password

    TABLESLEUTH_PASSWORD='at least 12 characters'

TableSleuth doesn't start without it. Everyone signs in with the same one, and whoever knows it can use
everything, including your AWS profile. There are no accounts.

- **Quotes:** put it in single quotes if it has `$` or `#` in it.
- **Staying signed in:** a browser is asked again after 30 days.
- **Signing out** only affects that browser. To sign everyone out, change the password.
- **Changing it:** change `.env`, and run `docker compose up --detach --wait`. That is also what to do when
  you have forgotten it.
- **Wrong passwords:** after 10 in a minute, TableSleuth waits before it checks another one. That counts for
  everyone together. Whoever is signed in already can go on.

TableSleuth uses HTTP on your own computer, where nobody can read along, and refuses it everywhere else.
Docker only opens its ports to your own computer. Running it on AWS and Azure, where the load balancer
adds HTTPS, comes in a later version.

## Tables on your computer

    LOCAL_TABLES_DIR=D:/lake

TableSleuth can read this folder and nothing else on your computer. You can enter paths as you know
them, such as `D:/lake/orders`, or as the containers see them, such as `/tables/orders`. Enter `/tables` under
**Add a table** and choose **Find tables** to see all of them.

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

Glue can have Iceberg and Delta tables, and both are listed. A Delta table counts as one when its table
property `spark.sql.sources.provider` or `table_type` is `delta`. Spark and Athena set them.

Hive tables in Glue have no history to inspect, but their Parquet files can be opened.

## The SQL page

    SQL_CONSOLE=true

This adds a page where you can run a `SELECT` on tables from the library, and speed tests with your own query. TableSleuth refuses everything that it doesn't know to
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

Programs don't sign in, but send a key in the `X-API-Key` header. Without a key in `.env`, they can't use
the API. Create one with `python -c "import secrets; print(secrets.token_hex(32))"`:

    TABLESLEUTH_API_KEY=

The API listens on port 8193. http://localhost:3101/api/docs describes it, once you have signed in.

## The database's password

Only programs on your own computer can reach the database, so the default password is enough there.
TableSleuth refuses to start with it when `ALLOWED_HOSTS` has other names than your own computer's. If the
database exists already, change its password first, and then `POSTGRES_PASSWORD` in `.env`:

    docker compose exec postgres psql -U tablesleuth -c "ALTER USER tablesleuth PASSWORD 'NEW ONE'"

Use letters and digits only, because the password becomes part of an address.

## Backups

The library, the history and all findings are in PostgreSQL. **Settings → Download** gives you one ZIP file with
a copy of it and your settings. Passwords, keys and catalog logins are left out, and the `README.txt` in the
file says which. The file also has the names of your tables and columns, and the SQL that you ran.

To restore one, or to make a copy without the browser, you need Python and
[uv](https://docs.astral.sh/uv/):

    uv run python make.py backup
    uv run python make.py restore backups/FILE

**Only restore files that you made yourself.** One that somebody else made or changed can run code in your
database.

`FILE` can be either kind. Restoring first saves the current database, and changes nothing if the backup can't
be read. It doesn't touch your `.env` and `config/`: copy what you need from `settings.env` and
`pyiceberg.yaml` in the ZIP file yourself.

With Docker only, in Bash, which on Windows comes with Git. PowerShell can't redirect files like this:

    docker compose exec -T postgres sh -c 'pg_dump --format=custom --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"' > tablesleuth.dump

These commands restore it. From a ZIP file, take out `database.dump` and use that. **The second command
deletes the current database,** so make a backup of that one first:

    docker compose stop api worker
    docker compose exec -T postgres sh -c 'dropdb --force -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
    docker compose exec -T postgres sh -c 'pg_restore --no-owner --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < tablesleuth.dump
    docker compose exec -T redis redis-cli FLUSHALL
    docker compose up --detach --wait

A backup from an older version is brought up to date when the application starts. Your tables are not in a
backup, and your settings are only in the one from the Settings page.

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
    git switch --detach v1.0.16
    docker compose up --detach --wait

Take the version you want from the [releases](https://github.com/jamesbconner/TableSleuth/releases). The
database is brought up to date by itself. It can't go back to an older version, except with a backup.

`docker compose up --build` makes the images from the source instead of downloading them.

## Removing it

`docker compose down --volumes` also deletes the database. Your tables stay as they are.
