# M6: Column profiles and speed tests

- **Status:** approved 2026-12-30, with all three decisions
- **Goal:** see what is in a column, and measure whether one version of a table is really faster to read
  than another.
- **Done when:** a speed test of a table before and after compaction shows the difference, how certain it
  is and where it comes from.

Trends, scheduled inspections and the SQL console are not part of this.

## What you will see

- **Profile** of the columns you choose, for any version of a table or a Parquet file: empty and
  different values, smallest and largest, average, quartiles, how the values are spread, and the most
  common ones.
- **Speed tab** on a table: the same query on two versions, side by side. For each: time, files, data
  read, requests to storage, and deletes that had to be applied. Then what explains the difference.
- **Three kinds of test:** read one column in full, find rows by a condition, and group by a column. You
  choose the columns and the value.
- **Earlier speed tests** of a table, so that you can look back after a compaction.
- **Indexes** in a Parquet file: which columns have a page index or a bloom filter, and a check of which
  parts of the file can be skipped for a value that you enter.
- **Newer types** in a Parquet file: which fields of a variant are stored as their own columns, and the box
  around the shapes in a geometry column.

## What was measured

Reading only. S3 numbers are from this PC, on two library tables of about 40 and 50 MB. The
profile was tried on 30 million generated rows, with the 1 GB limit that queries have.

| Question | Result |
|---|---|
| Can DuckDB say what a query read? | Yes: bytes, files, row groups and requests. A filter on a partition read 12 of 142 files |
| Is the first run a fair one? | **No.** It took up to 2.7 times as long as the next ones |
| And later runs? | Only without DuckDB's cache. With it, a second read took 0.02 seconds instead of 0.7, and measured nothing |
| How much do times vary after that? | Up to about 15% around the middle one, over six runs. 0.6 ran once and called 10% a difference |
| Does `count(*)` test a full read, as in 0.6? | **No.** DuckDB answers it from metadata, without reading the table |
| Can "rows scanned" be shown, as in 0.6? | **No.** DuckDB counts rows after the filter, and for position deletes after the deletes. The rows and deletes of a version are already known from the inspection |
| Can one profile cover 30 million rows? | Yes. The basics of 7 columns took 1.4 seconds from a local disk, and quartiles about one more |
| Are exact counts of different values possible? | Not always. With 30 million different texts, it ran out of memory. The estimate was at most 2% off |
| Can the most common values be estimated? | **No.** For columns with 100,000 different values or more, DuckDB's estimate named wrong ones. Exact counting worked up to a million |
| Does DuckDB use Parquet's page index? | **Not in this test.** It read as much with the index as without. So the page shows what an index allows, and a speed test doesn't show its effect |
| What does the bloom filter check say when there is no filter? | The same as "may be in there". So the page checks first whether there is one |

## Rules

- **Never guess.** Estimates are marked. Common values are only shown when they were counted exactly, and
  otherwise the page says that there are too many different ones.
- A speed test runs each version once without counting it, then five times, taking turns. It shows the
  middle time and the range. **When the ranges overlap, it says that there is no clear difference.**
- What explains a difference is only what was counted: files, bytes, requests and deletes.
- The page says that this is DuckDB on this computer. Spark or Athena can behave differently.
- No free SQL. Conditions are built from a column, a comparison and a value, and values are always passed
  as arguments. 0.6 took a filter as text and tried to recognize what is dangerous.
- Nothing is written to a table, a catalog or a temporary catalog. DuckDB reads both versions directly.

## Design

- DuckDB's connection moves from `services/samples/` to `services/queries/`, which all uses share. Its limits stay:
  no other files, no downloads, no changes to its settings. Measuring has to be switched on before those
  are locked.
- `services/profiles/` and `services/speed/`, each with a background task that can be cancelled. The time
  limit becomes 10 minutes instead of the 2 for a sample.
- One new table, `speed_tests`, with the two versions, the query, and what each run took and read.
- Page indexes and bloom filters come from DuckDB's `parquet_*` functions, in the separate process that
  already reads footers.

## Pull requests

1. [x] **Column profiles,** for tables and Parquet files. Moves the DuckDB connection.
2. [x] **Speed tests,** with the history. Removes the rest of the 0.6 code: `models/`,
   `services/profiling/`, the snapshot analyzer and their tests.
3. [ ] **Parquet indexes and bloom filters,** with the check for a value, and the newer types. New test
   files for each.

## Decisions

1. **Ask before a large read from S3?** Yes, above 1 GB. The page shows the size of the files
   that can be read, which is the most it can be. On this PC the data is a download that AWS charges for.
   A speed test reads it 12 times.
2. **Where do profiles go?** Only in Redis, for a week. They contain real values, and you wanted
   those kept out of PostgreSQL. Speed tests stay in PostgreSQL. They contain no rows, only the value that
   you filtered by.
3. **Only three kinds of speed test?** To start with. More come later, so adding a
   kind must stay easy: one entry with its name, its inputs and its query. Your own SQL fits the SQL console, which is off
   by default, better.

## Risks

- **Variant and geometry details were not tried yet.** DuckDB has fields for the box around geometries. If one
  of the two can't be read reliably, the page says so.
- **A download is slower than the query.** From this PC to S3, the connection can matter more than the
  table. That is why requests and bytes stand next to the time.
- **Large tables were not tried,** to avoid the download. The largest here has 16 GB. The first pull
  request tries one of its columns, if you agree to the read.
- **Peak memory, which 0.6 showed, is left out** unless DuckDB turns out to report it.
- **No table here has a version from before and after a compaction.** The test table `v2_compacted` has,
  but it is tiny. A larger one is made with Spark for the speed tests.
