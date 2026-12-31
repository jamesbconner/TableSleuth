# M3: Inspection pipeline

- **Status:** approved 2026-12-30, with all three decisions
- **Goal:** inspect a table in the background, and remember its history, files and schemas.
- **Done when:** inspecting a table twice reads only what is new the second time, and the file counts
  match Spark's for every test table that can be read, shown in the running application.

Browsing files, schemas and differences is M4. Findings are M5.

## What you will see

- **Inspect** on a table's page replaces "Check again" and does that check too. Adding a table starts
  its first inspection.
- **Progress** on the table's page and on the Tasks page. It can be cancelled, and goes on when the
  browser is closed.
- **History** on the table's page: each snapshot or version with its time, operation, files, delete
  files, rows and size.
- **Snapshots that are gone from the table stay in the history,** marked as such. In one of the real
  test tables AWS's maintenance has already removed all but one.
- **Partial results are labelled,** and name what is missing.

## What was measured

Reading only, on the test tables, real tables in Glue, S3 Tables and S3, and made-up large ones.

| Question | Result |
|---|---|
| Can an Iceberg snapshot's own totals be trusted? | Yes for file counts and stored rows, in all 21 snapshots of the 7 test tables PyIceberg opens. Sizes differ for v3 deletion vectors, see below |
| What does listing Iceberg files cost? | 4,110 files on S3 in 1.2 seconds |
| Are Delta's counts right for each version? | Yes, where Spark's are known. Versions whose log was cleaned up fail with an error, not with a low number |
| What does Delta history cost? | The list of versions is almost free. Totals cost 0.26 seconds for each version on S3, so 1,000 versions take over 4 minutes |
| How big is a list of 100,000 files? | 3.4 MB as Parquet with path, partition, rows and size. PostgreSQL returns it in 0.02 seconds, and a sorted, filtered page of it takes 0.07 seconds |

**Rows:** Iceberg's total counts stored rows, before row-level deletes. When a snapshot has such
deletes, the page says "stored rows" and doesn't guess how many are left. Delta's log does say.

**Deletion vectors:** several can share one file, and PyIceberg gives that file's whole size for each.
Adding them up counts it more than once, so sizes come from the snapshot's own totals, and lists count
each file once.

## Decisions

1. **File lists go into PostgreSQL, not into a folder.** The first plan stored them as Parquet files on
   a volume, or in a bucket when hosted. The same Parquet data fits in a database column. That removes
   the only folder the containers would share, one bucket to host, and a second thing to back up. Each
   table keeps its newest 10 lists; an older one can be read again while the table still has it.
2. **One kind of inspection, not "quick" and "full".** For Iceberg the difference is about a second. For
   Delta only the totals of old versions are slow, so the first inspection reads the newest 100, and
   "Read older versions" fetches 100 more. Older ones are listed without totals until then.
3. **Adding a table inspects it.** "Add all" then queues one task for each table.

## Design

### An inspection

1. Open the table and check it, as in M2. A table that can't be read ends here, with the reason.
2. Compare its id with the last one. If it changed, the table was created again: its history starts
   anew, and the old one is kept but no longer shown.
3. Save the snapshots that are not stored yet. A snapshot never changes, so a stored one is not read
   again.
4. Save the schemas that are not stored yet, with Iceberg's field ids so that renames are recognized.
5. List the files of the current version, unless that list is stored already.
6. Finish as **complete**, or as **partial** with what is missing. A snapshot without totals is not an
   error: they are shown as unknown.

Each step saves its own result, so cancelling loses only the current step, and the next inspection
goes on from there.

### Data

| Table | Contents |
|---|---|
| `inspections` | Table, task, state, current version, what is missing, start and end |
| `snapshots` | Table, the table's own id, snapshot id as text, parent, time, operation, totals, schema, whether it is still in the table |
| `schema_versions` | Table, the table's own id, schema id, fields |
| `file_lists` | Snapshot, number of files, the list as compressed Parquet |

Snapshot ids are text because JavaScript can't hold Iceberg's 64-bit numbers. Removing a table from the
library removes all of this, and stops an inspection that is running.

### Tasks

- **One inspection per table at a time,** enforced by the database. Asking for another returns the one
  that is running.
- **A worker that disappears is noticed.** A running task reports every 15 seconds. After a minute of
  silence it is marked as failed, so the table can be inspected again. Today it would seem to run for
  two hours.
- **Cancelling** works between steps, and between Delta versions. A single call to a library can't be
  interrupted, but its result is thrown away.

### Reading Delta's log

delta-rs 1.7.0 gets three cases wrong. Two of them give no error:

- **The start of the log is gone, and no checkpoint replaces it:** a version has too few files. So the
  names in the log folder decide which versions can be read, and the others have no totals.
- **A commit has no information about itself:** older operations get the wrong version. So this
  information is read from each commit's own file.
- **Only some files have deletion vectors:** the flat list of files fails. The nested one works.

## Pull requests

- [x] **1. Tasks.** What a task is about, one active task per table, and noticing lost workers.
- [x] **2. Iceberg.** The four database tables, and the inspection of Iceberg tables, with the API.
- [x] **3. Delta.** The same for Delta, with totals for the newest 100 versions and older ones on request.
- [x] **4. Pages.** Inspect, progress, History, partial results, and inspecting when a table is added.

2 and 3 are tested against Spark's answers for every snapshot and version. The 0.6 code for reading
history (`iceberg_metadata_service.py`, `formats/`) goes once M4's comparison no longer needs it as a
reference.

## Risks

- **Iceberg snapshots without totals.** They are optional in the format. The page shows "Unknown"
  rather than reading every manifest of every snapshot.
- **Branches and rollbacks.** The newest snapshot isn't always the current one. The history marks the
  current one; showing branches is M4.
- **Tables with 100,000 files or 1,000 snapshots** are only simulated here. M8 load-tests real ones.
- **A version that is committed during an inspection** is left for the next one.

## Not in M3

- Browsing files, comparing versions, schema changes as a timeline (M4)
- Stopping DuckDB queries (M4, with the first query)
- Inspecting on a schedule (later left out of 1.0, see `tasks/m7-plan.md`)
