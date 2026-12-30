# 0002: Rebuild the analysis code, and what to add

- **Date:** 2026-12-30
- **Status:** agreed
- **Checked with:** delta-rs 1.7.0, PyIceberg 0.12.0, DuckDB 2.0.1, PyArrow 27.0.0, boto3 1.44.23

The first plan carried the 0.6 services over and split their long functions. The libraries have
caught up with much of that code, so carrying it over would keep work that is no longer needed.

## Approach

1. **Start from the question a screen answers,** not from the 0.6 function that answered it.
2. **Use the library when it gives the right answer** on the test tables in `tests/fixtures/tables`.
   Write our own code only for what it can't do, and say why in the code.
3. **0.6 is a reference.** Its tests and thresholds show which cases matter. A feature may work
   differently, but nothing useful is dropped without saying so in the pull request.
4. **Each milestone deletes the 0.6 code it replaces,** so two versions never live side by side.

## What replaces what

| 0.6 code | Lines | Replacement | Checked |
|---|---|---|---|
| Delta log reader and adapter (`formats/delta*.py`) | 1,630 | `DeltaTable`: versions, `history()`, `get_add_actions()` | Correct file counts for five versions of the table whose old commits were cleaned up, which 0.6 undercounts. Deletion vectors are listed per file |
| Iceberg metadata service and adapter | 805 | PyIceberg `table.inspect`: snapshots, refs, partitions, files, manifests, history | Works on the v3 and evolved test tables, through path mapping |
| Parquet service | 408 | PyArrow footer, plus DuckDB's `parquet_*` functions | Fields exist; not yet compared with 0.6's results |
| Snapshot test manager | 209 | Nothing. DuckDB reads any snapshot directly | M0 |
| Delta forensics | 1,262 | Rewritten as one small module per finding in M5 | No library does this |
| File discovery, filesystem, path helpers | 840 | One storage service in M2 | To be designed |

## New features

"Format" means the format already has it. All of these only read.

| Feature | Why | Milestone |
|---|---|---|
| **Table features and compatibility:** format version, Delta protocol features, and what TableSleuth can't read | New features make tables unreadable for older engines. A clear message beats a wrong number | M2 |
| **S3 Tables status:** last run and failure reason of AWS's compaction, snapshot expiry and file cleanup, their settings, storage class and replication | AWS does this work, so the useful question is whether it succeeds. boto3 has the calls | M2 to M5 |
| **Branches and tags** | Refs keep old snapshots, and their files, alive | M4 |
| **Deletion vectors** as their own kind of delete, for Iceberg v3 and Delta | They replace position delete files, so 0.6's advice about delete files is wrong for them | M4, M5 |
| **Statistics files:** present, missing or older than the current snapshot | Engines plan worse without them | M5 |
| **Equality delete warning** | The draft of Iceberg v4 stops new ones, and PyIceberg can't scan them | M5 |
| **Iceberg v3 readiness:** what would change on upgrading, and which engine wrote the table | v3 is now supported by the main platforms | M7 |
| **Parquet indexes:** page index, bloom filters and size statistics, with a test of whether a value could be skipped | Shows why a filter is slow. DuckDB has `parquet_page_index` and `parquet_bloom_probe` | M6 |
| **Newer types:** variant, including which fields are shredded, and geometry with its bounding boxes | Format, and 0.6 doesn't know them | M4, M6 |
| **Delta clustering:** liquid clustering columns instead of only Z-order | Z-order advice doesn't apply to these tables | M5 |

## Orphan file detection and S3 Tables

Orphan file detection lists every file in a table's folder. S3 Tables give no independent view of
individual files, by design, so detection is turned off for them and the screen says why. It stays
as planned for other tables.

## Wait and see

- **Iceberg v4:** in development, not adopted. It replaces manifest lists, so our code should get
  metadata through PyIceberg and never parse it. That makes v4 mostly a library upgrade.
- **New Parquet footer:** proposed, not adopted.
- **ALP encoding for floating-point numbers:** in the format as a preview. Arrow and DuckDB can't read
  it yet, so files that use it should get a clear message.
- **Iceberg views, DuckLake, S3 Metadata inventory:** useful, but not for 1.0.

## Not proven

- There are no test tables yet for geometry and for row lineage after an upgrade. Each feature adds
  its own.

## Settled in M2

- delta-rs lists the right files, and DuckDB reads the right rows, for Delta tables with clustering,
  type widening, row tracking, variant, v2 checkpoints and column mapping.
- delta-rs itself can't read the rows of a table with type widening. Rows are read with DuckDB.
- PyIceberg 0.12.0 can't open an Iceberg table with a variant column. The compatibility report says so,
  and Iceberg variants wait for a version that can.

## Sources

- [Iceberg specification](https://iceberg.apache.org/spec/), [releases](https://iceberg.apache.org/releases/) and [PyIceberg 0.12.0](https://iceberg.apache.org/blog/apache-iceberg-python-0.12.0-release/)
- [Delta Lake](https://github.com/delta-io/delta/releases) and [delta-rs](https://github.com/delta-io/delta-rs/releases) releases
- [Parquet format releases](https://github.com/apache/parquet-format/releases) and [implementation status](https://parquet.apache.org/docs/file-format/implementationstatus/)
- [S3 Tables maintenance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-tables-maintenance.html) and [Iceberg v3 types](https://aws.amazon.com/about-aws/whats-new/2026/09/amazon-s3-tables-iceberg-v3-data-types/)
- DuckDB's [Delta](https://duckdb.org/docs/2.0/core_extensions/delta) and [Iceberg](https://duckdb.org/docs/2.0/core_extensions/iceberg/overview) extensions
