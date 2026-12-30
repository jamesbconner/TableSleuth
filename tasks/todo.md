# TableSleuth 1.0: web app on the Jidou stack

Status: **approved 2026-12-29**. Full plan: the "TableSleuth 1.0 plan" page.

## Before starting
- [x] Deployment: Docker Compose on the PC for 1.0; AWS Fargate and Azure Container Apps after 1.0
- [x] Query engine: DuckDB inside the Celery worker (no GizmoSQL, Hardcharger or Quack)
- [x] History: past inspections are stored in PostgreSQL
- [x] Repository: same one, 0.6 on a release branch
- [x] PyPI: publishing stops; M1 deletes `.github/workflows/publish.yml`
- [x] SQL console: yes, read-only, off by default (M7)
- [x] Orphan file detection: in 1.0, report only (M7)
- [x] Cloud order: AWS, then Azure, both with Terraform and guides written for a CDK user
- [x] Python: 3.14, moving to 3.15 when PyIceberg ships wheels for it
- [x] Approve the plan
- [x] `v0.6.1` is already merged to `main` on GitHub (PRs #71 and #72); only the local `main` is out of date
- [x] 0.6 kept on `release/0.6`; M0 started on `m0-experiments` from `origin/main`

## Milestones
- [ ] M0 Prove the risky parts (findings: `docs/decisions/0001-m0-findings.md`)
  - [x] Libraries install on Python 3.14 from wheels only
  - [x] Arrow, delta-rs and DuckDB in Celery workers; prefork pool chosen
  - [x] Windows-written and moved tables read through path mapping
  - [x] Equality deletes and v3 deletion vectors correct within memory limits
  - [x] 0.6 metadata workarounds: none still needed
  - [x] Test tables in `tests/fixtures/tables`
  - [ ] Real S3 and Glue table (needs a table name and an AWS profile)
- [ ] M1 Walking skeleton
  - [ ] Python 3.14 only: drop 3.13 from the CI matrix, `requires-python`, classifiers, and the ruff and mypy targets
- [ ] M2 Connect to tables
- [ ] M3 Inspection pipeline
- [ ] M4 Explorer
- [ ] M5 Findings and dashboard
- [ ] M6 Profiling and performance (terminal parity)
- [ ] M7 New abilities
- [ ] M8 Harden and release 1.0
- [ ] M9 Host on AWS (after 1.0)
- [ ] M10 Host on Azure, including Azure storage (after 1.0)

## Bugs found while planning (both reproduced on 0.6.1)
- [ ] `DeltaAdapter.list_snapshots` replays JSON commits from version 0 and ignores checkpoints, so file counts are too low once old commits are cleaned up
- [ ] `IcebergMetadataService.load_table` rejects every `s3://` metadata path because it uses a local `exists()` check

## Port change (2026-12-30)
Jidou already uses 5433 and 6380 on this PC, so TableSleuth uses 5434 (Postgres) and 6381 (Redis).
