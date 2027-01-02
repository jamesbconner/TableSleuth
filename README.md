# TableSleuth

[![CI](https://github.com/jamesbconner/TableSleuth/actions/workflows/ci.yml/badge.svg)](https://github.com/jamesbconner/TableSleuth/actions/workflows/ci.yml)
[![CodeQL](https://github.com/jamesbconner/TableSleuth/actions/workflows/codeql.yml/badge.svg)](https://github.com/jamesbconner/TableSleuth/actions/workflows/codeql.yml)
[![Images](https://github.com/jamesbconner/TableSleuth/actions/workflows/images.yml/badge.svg)](https://github.com/jamesbconner/TableSleuth/actions/workflows/images.yml)
[![codecov](https://codecov.io/gh/jamesbconner/TableSleuth/graph/badge.svg?token=SXREVJC93E)](https://codecov.io/gh/jamesbconner/TableSleuth)
[![Socket: Active](https://img.shields.io/badge/Socket-Active-brightgreen)](https://socket.dev)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

[![Version](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fjamesbconner%2FTableSleuth%2Fmain%2Fpyproject.toml&query=%24.project.version&label=version)](CHANGELOG.md)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fjamesbconner%2FTableSleuth%2Fmain%2Fpyproject.toml)](https://www.python.org/)
[![React](https://img.shields.io/github/package-json/dependency-version/jamesbconner/TableSleuth/react?filename=frontend%2Fpackage.json)](https://react.dev/)
[![TypeScript](https://img.shields.io/github/package-json/dependency-version/jamesbconner/TableSleuth/dev/typescript?filename=frontend%2Fpackage.json)](https://www.typescriptlang.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)

Forensics for Apache Iceberg tables, Delta Lake tables and Parquet files: what a table is made of,
how it changed, what is slowing it down, and what to do about it.

TableSleuth is a web application that runs on your computer in Docker. It reads tables from local
folders, S3, AWS Glue, Amazon S3 Tables, REST catalogs and SQLite catalogs, and **never writes to a
table or a catalog**.

![The findings of a table: many small files, with the numbers and the command that merges them](docs/images/findings.png)

- **Findings** say what is wrong with a table, show the numbers behind it, and give you the command to
  fix it. A dashboard collects them for all tables.
- **History** shows how a table grew, version by version, and compares any two versions.
- **Files, schema and rows** of any version, with deletes and deletion vectors.
- **Parquet details:** row groups, encodings, indexes, bloom filters, and which parts a filter can skip.
- **Column profiles and speed tests**, run by DuckDB.
- **Unused files** that still cost money, and what Iceberg version 3 would mean for a table.

[docs/features.md](docs/features.md) describes all of it.

## Status

1.0 is a new application. Version 0.6, with the terminal interface, is no longer developed. It stays on
PyPI and on the [`release/0.6`](https://github.com/jamesbconner/TableSleuth/tree/release/0.6) branch.

## Quickstart

You need Docker with Compose. The repository comes with small test tables, so you can look around
without a table or an AWS account of your own.

    git clone --branch v1.0.16 https://github.com/jamesbconner/TableSleuth.git
    cd TableSleuth
    cp .env.example .env

Put these lines in `.env`. The first is the password that you will sign in with, so choose your own, with
at least 12 characters. The others let TableSleuth read the test tables, and translate the paths that they
were written with:

    TABLESLEUTH_PASSWORD='choose your own'
    LOCAL_TABLES_DIR=./tests/fixtures/tables
    PATH_MAPPING=/fixtures=/tables

Then start it. The first time, this downloads the images, for Intel and ARM processors.

    docker compose up --detach --wait

1. Open http://localhost:3101, sign in, and choose **Add a table**.
2. Under "From a path", enter `/tables/delta/clustered`. It is inspected right away.
3. Look at its **Findings** and **History**.
4. Try `/tables/iceberg/v2_branches` and `/tables/delta/partitioned` too.
   [The list of test tables](tests/fixtures/tables/README.md) says what each one shows.

The Iceberg ones are marked "Limited". That only means that they were opened without a catalog, so
TableSleuth takes the newest metadata file as the current one.

`docker compose down` stops the application and keeps its data.

## Next steps

| | |
|---|---|
| [Setup](docs/setup.md) | Your own tables, AWS, the password, backups and updates |
| [Features](docs/features.md) | What each page shows, and how it knows |
| [Troubleshooting](docs/troubleshooting.md) | What the messages mean |
| [Architecture](docs/architecture.md) | How it is built, and the API |
| [Contributing](CONTRIBUTING.md) | Working on the code |

## Security

TableSleuth asks for a password, and only accepts connections from the same computer. Whoever knows the
password can use all of it, including the AWS profile that you gave it.
[Setup](docs/setup.md#the-password) has the details.

Licensed under [Apache 2.0](LICENSE).
