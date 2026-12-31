# M4: Explorer

- **Status:** approved 2026-12-30, with all three decisions
- **Goal:** move through a table's files, schemas, branches and rows, and compare any two versions.
- **Done when:** "What changed between these two snapshots?" is answered in the browser, with file
  counts that match what Spark recorded for every snapshot of the test tables.

Judging what is found, such as "too many small files", is M5. Column profiles and speed tests are M6.

## What you will see

A table's page gets tabs, each with its own address:

- **Overview:** what the page shows today, plus branches and tags and the table's properties.
- **History:** as today, plus which branch or tag points to a snapshot. Choose two to compare them.
- **Files:** the files of any version, sorted and filtered by partition, size and kind. Deletion
  vectors are their own kind, next to position and equality deletes.
- **Schema:** the columns now, with a search box, and every change: added, dropped, renamed, retyped.
- **Sample:** up to 100 rows of any version, after deletes, only when you ask for them.

And two new pages:

- **Compare:** two versions side by side, with the files added and removed, rows, sizes, deletes and
  schema changes.
- **Parquet file:** size, row groups, columns with their statistics, encodings and layout, and sample
  rows. Opens from the Files tab or by path. A folder, or a Hive table in Glue, lists its files first.

## What was measured

Reading only, on the test tables and on four of the real tables in Glue and S3 Tables.

| Question | Result |
|---|---|
| Does comparing file lists give the right answer? | Yes. Files added and removed match Spark's own numbers for every snapshot of the 7 test tables PyIceberg opens. Two lists of 100,000 files take 0.12 seconds |
| What does listing the files of an older snapshot cost? | 0.3 to 2.7 seconds on S3, with up to 4,110 files |
| Does DuckDB return the right rows for a version? | Yes, for every version of 17 of the 18 test tables, checked with a sum over the data. It can't open the other one, see below |
| What do 100 rows cost? | 5 to 25 seconds from the two large tables on S3. The first rows of a single Parquet file take 2 to 3 seconds when it is read in small pieces |
| What does a Parquet footer cost? | 0.2 to 0.4 seconds on S3 |
| Can DuckDB be kept away from other files? | Yes. With a list of allowed folders and its settings locked, it refused another folder and another bucket |
| Can a query on S3 be stopped? | Yes, 1.7 seconds after asking |

**0.6 compared totals, not files.** A compaction that replaced 100 files with 100 others showed as
"nothing changed". Comparing the lists shows both, and says that the rows stayed the same.

**What DuckDB can't open:** an Iceberg table that was moved or mapped, and also has files outside its own
folder. The page says so. Everything except its sample works.

## Decisions

1. **Sample rows are not saved in PostgreSQL.** They are the only thing TableSleuth reads that is your
   data and not a description of it. A sample stays in Redis for an hour and is then dropped. Saving it
   would show it again without a new read, but copies data into the database and its backups.
2. **Hive tables from Glue are included,** as a list of Parquet files, because 0.6 could open them. They
   have no snapshots, so they are not added to the library.
3. **DuckDB arrives now instead of in M6,** for the sample. PyIceberg can't read rows with equality
   deletes, and delta-rs can't read tables with type widening; DuckDB reads both. It adds about 260 MB to
   the image, as its extensions are built in.

## Design

### Files

- The list comes from PostgreSQL, where inspections store it. The API filters and sorts it and returns
  one page, so the browser never holds 100,000 rows.
- A version without a stored list gets one from a background task, with progress. Each table still
  keeps its newest 10 lists. A comparison protects its two lists until it is done.
- A version that is gone from the table can still be opened when its list is stored. If not, the page says
  that only its totals are known.

### Compare

- Files are matched by path. For Delta, a file whose deletion vector changed counts as "deletes changed",
  not as removed and added.
- Totals are shown when a list can't be read, with a note that the files can't be compared.
- Rows after deletes are only shown when the table's metadata gives them, as in M3.
- The address holds both versions, so a comparison can be bookmarked.

### Schema

- Iceberg columns are matched by their field id, so a rename is a rename. Delta has such ids only with
  column mapping. Without it, a rename shows as one column dropped and one added, which is also what it
  is.
- Each change links to the first version that has it. Iceberg can change a schema without writing a
  snapshot, so such a change is shown as "after" the snapshot before it, without a made-up time.
- When Delta versions in between were not read, the change is shown as "by" the first one that was.

### Branches and tags

- Each inspection stores them: name, kind, snapshot, and how long they are kept. They hold on to old
  snapshots and their files, so the History tab marks which snapshots are held.
- Delta has none, so the section is left out.

### Sample

- A background task with its own time limit. A watchdog calls DuckDB's `interrupt()` on a cancel or a
  timeout, as settled in M0. The memory limit and threads come from settings.
- Every query runs in a new connection that may only read the table's own places, with its settings
  locked. The extensions are in the image, so nothing is downloaded while running.
- Names and values are never put into the SQL as they come. There is no free SQL in M4.
- Long values are cut, with a note. Numbers too large for JavaScript are sent as text.

### Parquet files

- Read with PyArrow through the same storage service, so the same folders are allowed.
- The footer is a quick read, so the API does it with a time limit. Rows are a background task.
- Sample rows of one file are shown as stored, before any deletes, and say so.

## Pull requests

1. [x] **Files.** The tabs, and the file list of any version with paging, sorting and filters.
2. [x] **Schema, branches and tags.** Both timelines, the table's properties, and a new test table with
   branches and tags.
3. [x] **Compare.** Two versions, from the History tab or by address.
4. [x] **Parquet files.** One file by path or from a list, folders, and Hive tables in Glue.
5. [x] **Sample.** DuckDB in the worker, with its limits, for tables and Parquet files.

The 0.6 code goes with the piece that replaces it: `iceberg_metadata_service.py` and `formats/iceberg.py`
with 3; `parquet_service.py`, `file_discovery.py` and `filesystem.py` with 4. `formats/delta.py` goes with 3
too, but the rest of `formats/` stays until M5, because the Delta findings still use it.

## Risks

- **A sample from S3 can take 25 seconds.** The page shows that it is running and can be cancelled. If
  single-file reading turns out to be right for tables without deletes, it is much faster.
- **Catalogs with their own S3 keys.** DuckDB has to get the same ones PyIceberg uses. Tried here with one
  AWS account only.
- **Very wide tables.** Hundreds of columns make a sample hard to read, so columns can be chosen.
- **Geometry.** Spark 4.1 can write an Iceberg table with it, but PyIceberg can't open that table, and
  Delta doesn't support it. So such a table is refused, and in a Parquet file the page names the type
  and shows no values.

## Not in M4

- Findings, thresholds and statistics files (M5)
- Column profiles, filters on data, speed tests, Parquet page indexes and bloom filters (M6)
- Free SQL (M7)
- Iceberg tables with a variant column, until PyIceberg can open them
