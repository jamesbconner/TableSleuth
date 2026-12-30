# TableSleuth 1.0: web app on the Jidou stack

Status: **approved 2026-12-29**. Full plan: the "TableSleuth 1.0 plan" page.

## Before starting
- [x] Deployment: Docker Compose on the PC for 1.0; AWS Fargate and Azure Container Apps after 1.0
- [x] Query engine: DuckDB inside the Celery worker (no GizmoSQL, Hardcharger or Quack)
- [x] History: past inspections are stored in PostgreSQL
- [x] Repository: same one, 0.6 on a release branch
- [x] PyPI: publishing stops; M1 deletes `.github/workflows/publish.yml`
- [x] SQL console: yes, read-only, off by default (M7)
- [x] Orphan file detection: in 1.0, report only (M7). Turned off for S3 Tables, which hide individual files by design
- [x] Cloud order: AWS, then Azure, both with Terraform and guides written for a CDK user
- [x] Python: 3.14, moving to 3.15 when PyIceberg ships wheels for it
- [x] Approve the plan
- [x] `v0.6.1` is already merged to `main` on GitHub (PRs #71 and #72); only the local `main` is out of date
- [x] 0.6 kept on `release/0.6`; M0 started on `m0-experiments` from `origin/main`

## Milestones
- [x] M0 Prove the risky parts (findings: `docs/decisions/0001-m0-findings.md`)
  - [x] Libraries install on Python 3.14 from wheels only
  - [x] Arrow, delta-rs and DuckDB in Celery workers; prefork pool chosen
  - [x] Windows-written and moved tables read through path mapping
  - [x] Equality deletes and v3 deletion vectors correct within memory limits
  - [x] 0.6 metadata workarounds: none still needed
  - [x] Test tables in `tests/fixtures/tables`
  - [x] Real tables on S3, in Glue and in S3 Tables
- [x] M1 Walking skeleton
  - [x] Remove the 0.6 interfaces, GizmoSQL, CDK and PyPI publishing
  - [x] Tools and dependencies in line with Jidou, matching pre-commit versions, Dependabot
  - [x] With the new frontend: put `javascript-typescript` back in `codeql.yml`
  - [x] Python 3.14 only: drop 3.13 from the CI matrix, `requires-python`, classifiers, and the ruff and mypy targets
  - [x] React app: page frame, themes, error handling
  - [x] API, worker, PostgreSQL, Redis and nginx in Compose, with health checks, Alembic and a smoke test in CI
  - [x] Task records, live progress over WebSocket, and the Tasks page
  - [x] Optional API key, layering and complexity checks
  - [x] Generated frontend types, checked in CI
  - [x] `make.py` in place of the Makefile
  - Celery beat moved to M7, where scheduled inspections need it
  - [x] `PRODUCT.md`, `DESIGN.md` and a new `CLAUDE.md`

From M2 on, 0.6 code is rebuilt on the current libraries rather than carried over, and ten features are added: `docs/decisions/0002-rebuild-and-new-features.md`

- [x] M2 Connect to tables, compatibility report, S3 Tables status (to M5)
  - Plan and progress: `tasks/m2-plan.md`
- [ ] M3 Inspection pipeline
  - Plan and progress: `tasks/m3-plan.md`
  - A worker that is killed outright (power loss, Docker crash) leaves its task "running" until Redis hands it out again after 2 hours. Detect this sooner, for example with a heartbeat
- [ ] M4 Explorer, with branches and tags, deletion vectors and newer types
  - Cancelling can't interrupt a blocking call. DuckDB queries need the `interrupt()` watchdog from M0
- [ ] M5 Findings and dashboard, with statistics files, equality deletes and Delta clustering
  - S3 Tables: a compaction that AWS calls successful can still leave many small files. Seen on a real table with files far below the target size. Compare the file sizes with the target instead of trusting the state
- [ ] M6 Profiling and performance (terminal parity), with Parquet indexes and bloom filters
  - Start from `services/profiling/gizmo_duckdb.py` on `release/0.6`: column profile SQL, `EXPLAIN` parsing, filter checks
  - 0.6 registered each snapshot as a table in a local SQLite catalog, so that two versions could be queried side by side under their own names without changing the real table. 1.0 keeps that ability: two named, fixed snapshots per test, held only for the test and never written to a catalog
- [ ] M7 New abilities, with Iceberg v3 readiness and scheduled inspections (Celery beat)
- [ ] M8 Harden and release 1.0
- [ ] M9 Host on AWS (after 1.0)
- [ ] M10 Host on Azure, including Azure storage (after 1.0)

## Bugs found while planning (both reproduced on 0.6.1)
- [ ] `DeltaAdapter.list_snapshots` replays JSON commits from version 0 and ignores checkpoints, so file counts are too low once old commits are cleaned up
- [ ] `IcebergMetadataService.load_table` rejects every `s3://` metadata path because it uses a local `exists()` check
- [x] `resources/examples/delta_forensics.py` read `SnapshotInfo.version`, which does not exist
- [ ] `DeltaForensics.analyze_storage_waste` calls live files waste when the table has deletion vectors, so it recommends `VACUUM` with 100% waste. A delete removes and re-adds the same file. Seen with `tests/fixtures/tables/delta/deletion_vectors`. Goes away when M5 replaces this code
- [ ] `resources/examples/inspect_s3_tables.py` fails on a Windows console when it prints a tick

## CodeQL baseline (2026-12-30, before the removal)
151 alerts, 81 of them in files that stay. The path and log injection ones should start from the 0.6 API,
so check them again once it is gone. M2 adds allowed folders before any path comes from a request again.

## Port change (2026-12-30)
Jidou already uses 5433 and 6380 on this PC, so TableSleuth uses 5434 (Postgres) and 6381 (Redis).
