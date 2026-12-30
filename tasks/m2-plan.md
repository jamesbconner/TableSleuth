# M2: Connect to tables

- **Status:** approved 2026-12-30
- **Goal:** find an Iceberg or Delta table in a catalog, on S3 or in a local folder, see whether
  TableSleuth can read it, and add it to a library.
- **Done when:** a Glue table, a Delta table on S3 and a local Iceberg table written on Windows can all
  be added and pass their check, shown in the running application.

Reading a table's history and files is M3. Opening single Parquet files is M4.

## What you will see

- **Tables:** the library, with name, format, source, size of the current version and what the last
  check said. Filter, rename and remove. Removing never touches the table itself.
- **Add a table:** pick a catalog, then a namespace, then a table. Or enter an S3 or local path, and
  the format is detected.
- **Table page:** the compatibility report, and for S3 Tables the state of AWS's maintenance.
- **Status:** the existing page also lists AWS and each catalog, and says what is wrong with one that
  fails. It never shows a secret. A separate Settings page waits until there is something to set (M5).

## Design

### Configuration

| Setting | Meaning |
|---|---|
| `config/.pyiceberg.yaml` | The catalogs, in PyIceberg's own format. The folder is mounted read-only and ignored by Git |
| `AWS_CONFIG_DIR`, `AWS_PROFILE` | The folder with the AWS profile, mounted read-only. Empty by default |
| `LOCAL_TABLES_DIR` | One folder on the PC that holds tables, mounted read-only as `/tables`. Empty by default |
| `PATH_MAPPING` | Other names for that folder in the metadata, such as `warehouse=/tables`. More folders go in a Compose override file |

Catalogs can't be edited in the browser, so no secret passes through it.

### Reading safely

1. **Every path is checked in one place.** Local reads stay inside the mounted folders, after
   resolving links and `..`. This also covers paths written inside a table's metadata, because a
   table from elsewhere could name any file.
2. **SQLite catalogs are opened read-only.** PyIceberg normally creates its tables in the file, which
   is a write. Tested: with `mode=ro` and `init_catalog_tables=false`, listing works and the file does
   not change. Their paths go through the path mapping too.
3. **A table never chooses its reader.** PyIceberg lets a table's own properties name the class that
   reads its files, which would skip the checks above. Tables opened through a catalog need our
   reader set explicitly too, and so do any storage addresses in their properties.
   A REST server also sends settings, with the catalog and with each table. Only harmless ones are kept.
4. **Every remote call has a timeout,** and runs outside the API's event loop. A catalog that hangs
   doesn't block the others.
5. **Errors are translated:** no credentials, expired credentials, no permission, not found, not
   reachable. The original text can contain paths and account ids, so it only goes to the log.

### Compatibility report

A table gets one of three results, with the reasons:

| Result | Meaning |
|---|---|
| Readable | It only uses features that are checked against our test tables |
| Readable with limits | Something can't be shown. The report says what, for example rows behind equality deletes |
| Not readable | A library refuses it, or it uses a feature we have not checked |

A feature counts as checked only when a test table proves it. That matters because delta-rs opens
tables with clustering, row tracking, type widening, variant and v2 checkpoints, and opening one
doesn't prove that the numbers are right. It refuses features it doesn't know, with a clear error.

The report also shows the format version, the features in use, and the engine that last wrote the
table when the metadata says so.

### Data

One new table, `tracked_tables`: name, format, source (catalog or path), identifier, location, the
table's own id, the last check and its time. A source and identifier can be added only once. If the
table's own id changes, it was dropped and created again, and the page says so.

## Pull requests

- [x] **1. Storage.** Allowed folders, path mapping and S3 access in one service, with the PyIceberg
      `FileIO` from M0. Tests for links, `..`, Windows paths and paths inside metadata.
- [x] **2. Connections.** Read the catalog file, list namespaces and tables, check each catalog and
      AWS. New rows on the Status page.
- [x] **3. Opening tables.** Detect and open both formats, and write the compatibility report. New test
      tables from Spark: clustering, row tracking, type widening, variant, v2 checkpoints and column
      mapping for Delta; variant and default values for Iceberg v3.
- [x] **4. Library.** The database table, the API, and the Tables, Add and table pages.
- [ ] **5. S3 Tables.** Last run and failure reason of compaction, snapshot expiry and file cleanup,
      their settings, storage class and replication. Orphan file detection is marked as unavailable.

Each one deletes the 0.6 code it replaces. Code that M3 to M6 still need as a reference stays until
then. An AWS stand-in (moto) covers S3 and Glue in CI.

## Risks

- **Real AWS.** The stand-in doesn't test permissions, S3 Tables or expired credentials. Before the
  milestone is called done, 2 to 5 are tried with a read-only profile on the maintainer's PC.
- **Temporary AWS credentials expire,** and a container can't renew a sign-in made on the PC. The
  Status page has to say so clearly.
- **Tables with files outside their own folder.** Checked in 3: PyIceberg finds them through path
  mapping. DuckDB fails when such a table was also moved, so M4 needs a clear message for that.
- **Paths in a Delta log.** delta-rs lists files that a table names outside its folder. M4 has to check
  each one before it reads any.
- **Catalogs with thousands of tables.** Lists load one namespace at a time.

## Not in M2

Inspections, history and file lists (M3). Parquet files by path, and tables that Glue lists as Hive
(M4). Unity Catalog, Azure and Google storage.
