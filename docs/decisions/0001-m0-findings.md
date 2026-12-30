# 0001: What the M0 experiments settled

- **Date:** 2026-12-30
- **Status:** finished. Real AWS was tested on the same day, after the local experiments
- **Versions:** Python 3.14.11, DuckDB 2.0.1, PyIceberg 0.12.0, delta-rs 1.7.0, PyArrow 27.0.0,
  Celery 5.7.0, in a Linux container on Docker Desktop for Windows

## Decisions

1. **Python 3.14.** Every planned backend library installs from wheels alone.
2. **DuckDB runs in the Celery worker.** It matched Spark on all 18 snapshots of five Iceberg
   tables (copy-on-write, position deletes, equality deletes, v3 deletion vectors, schema and
   partition changes) and on both Delta tables.
3. **Drop 0.6's Iceberg metadata rewriting** (`iceberg_manifest_patch.py`). None of its three
   workarounds was needed here: uppercase file formats, older snapshots and relative paths.
4. **Path mapping, in two parts.** Both worked on moved tables and on tables written on Windows
   with relative, `C:/` and `C:\` paths.
   - DuckDB: pass the table *folder* with `allow_moved_paths=true`, and name the metadata file
     through `version` and `version_name_format`. Passing the metadata file itself fails.
   - PyIceberg: a small `FileIO` subclass that translates recorded paths.
5. **Prefork worker pool.** The thread pool cannot cancel or time out a task.
6. **Our own watchdog stops queries.** A thread calls DuckDB's `interrupt()` on a time limit or
   a cancel flag in Redis: 16 of 16 queries stopped. Celery's soft limit stopped 7 of 16.
   Celery's hard limit stays as the backstop.
7. **Default limits: 1 GB and 4 threads per query,** with spill to disk. On 30M-row tables with
   10% of rows deleted, count, group, distinct and sort were all correct from 512 MB up, in
   5 seconds or less. At 256 MB some failed with a clean out-of-memory error.
8. **DuckDB extensions are built into the image,** so workers need no download at run time.

## Rules for the code

- Never use delta-rs in the Celery parent process: after a fork, it crashed every delta-rs job
  in the test. Import and use native libraries inside tasks.
- Read `self.request.id` before starting a thread. It is `None` inside one.
- An interrupted query can raise `RuntimeError` as well as `duckdb.InterruptException`.
- PyIceberg refuses to scan snapshots with equality deletes. List files with
  `table.inspect.files()`, which works, and read rows with DuckDB.
- delta-rs needs `engine="datafusion"` to read tables with deletion vectors.
- A worker process killed for using too much memory is replaced and its job fails cleanly.

## Real AWS

- PyIceberg opened Iceberg v2 tables from Glue and S3 Tables in about a second each, and listed the
  files of the largest, with 600 million rows and 4,110 files, in about a second more.
- DuckDB counted the same rows as the tables' metadata on five of them.
- S3 Tables returned when its compaction, snapshot expiry and file cleanup last ran.
- delta-rs wrote and read a small table on S3.
- Not tested: missing permissions and expired credentials.

## Not proven

- **Iceberg tables with files outside their own folder.** DuckDB's moved-path option may not
  find them; check in M2.
- **Several large queries at once,** and tables with very many files: load-tested in M8.
