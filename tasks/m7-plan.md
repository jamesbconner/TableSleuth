# M7: Trends, unused files, Iceberg v3 and a SQL console

- **Status:** approved 2026-12-31
- **Goal:** TableSleuth shows how your tables change, finds files that nothing uses, says what an upgrade to Iceberg v3 would mean, and lets you ask your own questions in SQL.
- **Done when:** a table shows its growth over time, a planted unused file is found and nothing else is, and the console refuses every query that could
  write.

## What you will see

- **Trends** on a table: size, rows, files and deletes over time, from its own history.
- **Unused files** of an Iceberg table: how many, how large and how old, with their paths and the command
  that removes them. TableSleuth deletes nothing.
- **Iceberg v3** on a table that is not v3 yet: what would change, what stands in the way, and which
  engines could no longer read it.
- **SQL console,** when you turn it on: your own `SELECT` on tables from the library, with any two or more
  versions side by side, and the result as a table or a CSV file.

## What was tested

Reading only. The numbers for S3 are from eight Iceberg tables in the library.

| Question | Result |
|---|---|
| Is DuckDB, limited as it is today, safe for free SQL? | **No.** `COPY … TO`, `ATTACH` and `EXPORT DATABASE` wrote files into the allowed folder. On S3, every bucket that your AWS profile can write to would be open |
| Is it enough to accept only `SELECT`? | **No.** DuckDB calls `WITH d AS (DELETE …) SELECT …` a `SELECT`, and it deleted rows. It also has functions that expire Iceberg snapshots and rewrite files |
| Can a query be checked reliably? | Yes, in its parsed form. Deletes, tables and functions are all visible there, also in the cases above |
| How long does it take to find unused files? | At most 2 seconds. The largest table has 4,118 files, which took 0.8 seconds to list |
| Does the comparison raise false alarms? | Not on these tables. All eight had exactly the files that their metadata names. So there is also no real unused file here to test with |
| Which engines read Iceberg v3? | By AWS's documentation: Spark on EMR 7.12 or Glue 5.1 and later, S3 Tables, and Redshift with limits. **Athena can't.** Trino calls its support experimental |
| Can an upgrade to v3 be undone? | Not with standard operations, AWS says |

## Rules

- **The console only runs what it knows.** A query is parsed first. Every part of it must be on a list of
  allowed parts: kinds of node, tables and functions. Anything else is refused by name, also what a
  later DuckDB version adds. What runs is the checked form, not the text.
- Tables in the console are only those that you chose from the library. No paths, no other files.
- The console is off, and is turned on in `.env`. No page or request can turn it on, because
  TableSleuth has no login.
- **A file is only called unused when that is certain:** no snapshot, branch, tag, statistics or older
  metadata file names it, and it is at least 3 days old, like Iceberg's own default. A write that is still going on
  looks the same as an unused file.
- When something can't be read, or the folder also holds another table, there is no list at all but a reason.
- S3 Tables have no check for unused files, by design. For Delta, the existing finding about `VACUUM` stays.
- What engines can read comes with its source and date, because it changes.

## Design

- **Trends:** from the snapshots that are already stored. No new library: simple charts of our own, as for
  profiles, with a table next to them.
- **Unused files:** a background task in `services/inspection/`. Paths are compared without `s3a://` or
  `s3://`, since both can name the same file.
- **v3:** a rule set next to the findings, from what the inspection already has: position deletes, equality deletes,
  writers seen and catalog.
- **Console:** `services/console/`, with the same DuckDB connection and limits as speed tests: memory, 2 minutes,
  1,000 rows shown. Results stay in Redis for an hour, like samples.

## Pull requests

1. [x] **Trends,** on the History page
2. [x] **Unused files of Iceberg tables.** Tested with files planted in the test tables, against Spark's answer.
3. [x] **Iceberg v3 readiness.** New test table that was upgraded.
4. [ ] **SQL console.** The list of refused queries is its main test.

## Decisions

1. **Scheduled inspections?** Not in 1.0. 0.6 had none, and on a PC they only run while it is on.
   To be looked at again with hosting (M9), if there is a need.
2. **Is the text of console queries kept?** Yes, the last 50, in PostgreSQL. They can contain values from your data.
   The results are not kept there.
3. **Can the console only use tables from the library?** Yes. With free paths, a query could read anything
   that your AWS profile can.

## Risks

- **The console is the first place where someone's text is run.** If the check has a gap, your AWS permissions
  are the last line of defence. A profile that can only read makes a mistake harmless, so the README will
  recommend one for the console.
- **Some useful SQL will be refused at first,** such as `PIVOT`, which DuckDB can't give in its parsed
  form.
- **Unused files were only tried on up to 4,118 files.** A table with millions of files takes longer, and
  the task has a time limit.

## Sources

- AWS: [Iceberg v3 in S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/working-with-apache-iceberg-v3.html),
  [guidance on v3](https://docs.aws.amazon.com/prescriptive-guidance/latest/apache-iceberg-on-aws/table-spec-v3.html),
  [Redshift](https://docs.aws.amazon.com/redshift/latest/dg/iceberg-v3-features.html) and
  [Athena](https://docs.aws.amazon.com/athena/latest/ug/querying-iceberg.html)
- [Iceberg specification](https://iceberg.apache.org/spec/),
  [removing orphan files](https://iceberg.apache.org/javadoc/1.9.0/org/apache/iceberg/spark/actions/DeleteOrphanFilesSparkAction.html)
  and [Trino's connector](https://trino.io/docs/current/connector/iceberg.html)
