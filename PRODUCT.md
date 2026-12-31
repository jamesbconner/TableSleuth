# Product

<!-- impeccable:product-schema 1 -->

Describes TableSleuth 1.0. `tasks/todo.md` shows how much of it exists.

## Platform

web

## Users

A technical operator who runs the Docker Compose stack and knows table formats. Today that is one
person, the maintainer. Decisions should leave room for others who host it themselves, without
building for them yet.

## Product Purpose

TableSleuth inspects Apache Iceberg tables, Delta Lake tables and Parquet files, and explains what
state they are in: what changed, which files make up a table, what slows it down and what needs
maintenance. It remembers earlier inspections, so it can show how a table develops. It succeeds when
the operator can see why a table is slow or large, and what to do about it, without writing scripts.

## Positioning

Table formats come with commands that print metadata, and cloud platforms show their own tables.
TableSleuth works across formats and catalogs, looks below the table at individual files, and turns
what it finds into ranked findings with the evidence beside them.

## Operating Context

- Runs with Docker Compose on the operator's own computer. After 1.0, also on AWS and then Azure: the
  same containers, put there for a few days and then removed. It is not a service that runs all year.
- Reads tables from local folders, S3, AWS Glue and S3 Tables.
- Inspections run as background tasks with live progress. DuckDB runs inside the worker.
- One password for everyone who uses an installation, without accounts or roles. Ports are only open on
  the same computer. Hosted, it needs HTTPS. Programs use an API key.

## Capabilities and Constraints

- **Read-only.** TableSleuth never writes to a table or a catalog. It recommends `OPTIMIZE` or
  `VACUUM`, and never runs them.
- Explorer for snapshots, branches, files, schemas and deletes; findings; column profiles;
  performance comparison; Parquet file details.
- A SQL console, read-only and off by default.
- Orphan file detection, which only reports. It is off for S3 Tables, because they give no view of
  individual files by design.
- Credentials stay on the server. The browser never receives one.
- Not in 1.0: accounts and roles, Google storage, Apache Hudi, phone layouts, language models.

## Brand Commitments

- Name: **TableSleuth**. The logo is a table under a magnifying glass (`frontend/public/favicon.svg`).
- It looks like a sibling of Jidou, the maintainer's other application.

## Evidence on Hand

- `docs/decisions/` holds the design decisions and what was tested.
- `tests/fixtures/tables/` holds test tables with the answers Spark gave for them.
- There are no testimonials, customers or benchmarks. Don't invent any.

## Product Principles

- **A clear "can't read this" beats a wrong number.** Name what is missing, and label partial results.
- **Show the evidence.** A finding shows the numbers it is based on. Measured values and estimates
  look different.
- **Never change what is being inspected.**
- **Remember.** Past inspections are kept, and snapshots that were read once are not read again.
- **Use what the platform knows.** When AWS maintains a table, show whether that maintenance worked.
