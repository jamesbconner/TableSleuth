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
**There is nothing to run on `main` yet**, only the analysis code and its tests.

To use TableSleuth today, install 0.6.1, the last version published to PyPI. It has the terminal
and web interfaces, and its documentation is on the
[`release/0.6`](https://github.com/jamesbconner/TableSleuth/tree/release/0.6) branch.

    pip install "tablesleuth[web]==0.6.1"

## What is here

| Path | Contents |
|---|---|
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

See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow. Licensed under [Apache 2.0](LICENSE).
