# Features

TableSleuth only reads. Where it recommends a command, you run it yourself.

A clear "can't read this" is better than a wrong number. So values that aren't known are shown as
"Unknown", estimates say that they are estimates, and lists that aren't complete say what is missing.

## Adding tables

**Tables → Add a table** opens a table from a catalog or by its path. Choose its name, or **Show details** for a
path, to see its format, rows, size, last change and columns before you add it. All tables of a namespace can
be added at once.

**Find tables** lists every Iceberg and Delta table in a folder and in all folders in it, on your computer or on
S3, so that you don't have to know each path. It doesn't look inside tables, and leaves out folders whose names
start with `_` or a dot. It stops after 15 seconds or 1,000 tables, and says so. An Iceberg table that a catalog
has is better added from there, because only the catalog knows which version is the current one.

Each table gets a report first:

| State | Meaning |
|---|---|
| Readable | Everything works |
| Limited | It can be read, but something is missing. The overview says what |
| Not readable | It uses something that TableSleuth or its libraries don't know. The overview says what |

Then it is inspected in the background. **Inspect** does that again whenever you want. There are no
inspections by a schedule.

A table is remembered by the name of its catalog in `.pyiceberg.yaml`. When that name is changed or removed,
the **Tables** page and the table's own page say so. Choose the catalog's new name there to move its tables. A
table only moves when the catalog has the same one: its id has to match, or its location when it has no id.
Everything known about it stays.

The **Tables** page lists them with their open findings. Click a column's heading to sort by it: with **Open
findings**, the tables that need the most attention come first. The order is remembered in your browser.

## Dashboard

How many tables there are, how many findings are open, how many changes the tables had in the past
7 days, and how many tables could not be checked. Each number leads to its list.

**Connections** says where tables can be read from, and whether that works: AWS, the folder with local tables, and
REST catalogs. What is not set up is left out. **Details** leads to the Status page.

Below are running tasks, the changes, and the tables that could not be checked. A change is a new finding, a
resolved one, or an inspection that found new versions. Filter them by the name of the table, and choose how many
are shown.

![The dashboard](images/dashboard.png)

## Findings

What is wrong with a table, with the numbers behind it and, where there is one, a command for Spark. The
**Findings** page has them for all tables: a row for each table with open findings, the worst first, which opens to
show them. **Open table** leads to the table's own findings, where you can dismiss them.

Small files, deletes and old snapshots of an Iceberg table in Glue also have a command for Athena, and say how it
differs from the one for Spark. Athena only works on tables of version 2, so others don't have it, and neither do
names with other characters than lowercase letters, digits and underscores.

| Finding | For |
|---|---|
| Small files | Iceberg, Delta |
| Partitions too small, uneven partitions | Iceberg, Delta |
| Deleted rows build up | Iceberg, Delta |
| Columns without smallest and largest value, so that a search by them opens every file | Iceberg, Delta |
| Equality deletes | Iceberg |
| Many old snapshots | Iceberg |
| Too many manifests | Iceberg |
| Outdated statistics | Iceberg |
| Maintenance by AWS that fails or is off | Iceberg in S3 Tables |
| Files of old versions, past the time they are kept | Delta |
| Long log since the last checkpoint | Delta |
| Clustering or Z-order that has worn off | Delta |
| Changes that copy many rows | Delta |

A finding resolves itself when an inspection no longer sees it. You can dismiss one with a note. It
returns when it gets worse. The limits under **Settings** decide for all tables when something counts as a
finding.

**Save as CSV** writes a table's findings to a file, also the dismissed and resolved ones, and what
could not be checked.

## Saving as CSV

Findings, history, files, profiles, speed tests and the results of the SQL page each have a **Save as CSV**
button. The numbers in the file are exact, where the page rounds them.

- **History** has every version, also those that the page has not loaded yet.
- **Files** has every file that the filters let through, on all pages, in the order that is shown. Paths are
  written as the table's metadata has them.
- **Profile** has one row for each column that was profiled. Long values are cut, and the limits in the
  spread are rounded, as on the page.
- **Speed** has two rows for each of the 50 newest tests, one for each version.

An apostrophe stands before text that a spreadsheet would run as a formula. Excel rounds numbers of more than
15 digits when it opens a CSV, and ids of Iceberg snapshots are longer. To keep them, load the file with
**Data → From Text/CSV** and choose **Text** for that column.

## History

Every snapshot or version, with its files, rows and size, also those that the table has dropped since
an earlier inspection. Charts show how size, rows and files developed. **Compare** shows the difference
between two versions: totals, columns, and the files that were added, removed or got other deletes.

**Compare the rows** there counts the rows that were added and removed, and shows up to 50 of each. Choose the
columns that identify a row, such as an id, to see also which rows changed, in which columns, and the values before
and after. The page says first how much this reads: only the files that differ, or every file when a column was
renamed or got another type, or when a delete file doesn't say which data files it is for. Only columns that both
versions have are compared. The rows are kept for an hour.

It works in memory. With the usual 1 GB, that is enough for about 6 million rows of each version in the files it
reads. For more, raise `DUCKDB_MEMORY_LIMIT`.

**Details** opens a version: which engine wrote it, what it added and removed, and everything else that its
writer recorded, such as the id of the query. Deleted rows that a version still stores are counted, with
their share. Two deletes of an Iceberg table can name the same row, so there the number is the most that it can
be. With equality deletes it is unknown, because only reading the data would show it.

![The history of a table](images/history.png)

## What changes leave behind

The overview shows these also when they are no problem:

- **Delta:** the files that only old versions use, and their size. This says "at least", because Delta's log forgets
  old files in time. It also says how many of them `VACUUM` would delete now. The others are still too young.
- **Delta:** the commits since the last checkpoint. An engine reads each of them to open the table.
- **Iceberg:** the files that the current snapshot doesn't have, and their size. Older snapshots, other branches and
  tags keep them. It also says how many of them expiring old snapshots would delete now, by the table's own settings.
  Files with metadata are not counted. This reads the metadata of every snapshot, so a table with more than 1,000
  snapshots or manifests, or a million files in them, is left out, and the page says so.

## Files

The files of any version, with their partition, rows and size, and which delete files or deletion
vectors belong to them. They can be sorted and filtered.

Above the list you see how many there are of each size. Click one to list only those, and click it again to
list all.

![The files of a table, with a deletion vector](images/files.png)

## Schema

The columns, and in which version each one was added, removed, renamed or got another type. At the top you can
choose any version to see the columns that it had.

Each column of an Iceberg table has a field id, which stays the same when it is renamed. Delta tables only have
them with column mapping.

**Files to open** says how many data files a search for one value of a column has to open, on average, and how much
of the data that is. Click the heading to see the fastest columns first. A column that opens nearly every file is
worth sorting or partitioning the table by, if you often search by it. The numbers come from the metadata: the
partitions, and the smallest and largest value of each file. A file without those limits is always opened. For
an older version, list its files first. The size of each column is only known for Iceberg tables.

## Sample

Some rows of any version, without the deleted ones: 10, 100 or 1,000, with all columns or those that you
choose. Fewer columns mean less to read. With 1,000 rows, at most 50 columns are read at once. They are read only
when you ask, and kept for an hour. Choose the version at the top, as for **Profile** and **Files**.

## Profile

Nulls, different values, limits, average, quartiles and the most common values of the columns that you
choose. This reads those columns in full, and asks first when that means a large download.

Profiles are kept for a week. Those from earlier are listed below the newest ones. Click one to see all of it.

## Speed

Runs the same query on two versions of a table, and shows the times and how much had to be read. DuckDB
runs it on your computer, so Spark or Athena can behave differently.

| Test | What it runs |
|---|---|
| Read a column | One column of every row |
| Find rows | All columns of the rows that match a condition |
| Group by a column | The number of rows for each value |
| Count different values | How many a column has, without nulls |
| Smallest, largest and average | Of one column. Only numbers have an average |
| Your own query | One `SELECT`, where `this_table` stands for the version that is tested |

Your own query needs the [SQL page](setup.md#the-sql-page) to be turned on, and has the same rules. Queries
and conditions that you write are stored with the test.

You choose whether each version is measured 5, 10 or 20 times. One is called faster only when chance alone
would rarely show such a difference, in fewer than 1 of 100 tests. More runs can show a smaller difference,
but read more data.

Earlier tests are listed below the newest one. Click one to see everything that it measured.

## Unused files

Files in the table's folder that no version uses. They are left behind by writes that failed, for example.
Files younger than three days are not judged, because a write can still be going on. For Delta tables it is
as long as the table keeps deleted files, which is a week unless it says otherwise. When something can't be told for certain, there is no list at all, because deleting a wrong
file destroys a table.

For Delta tables, files that only older versions need are not listed here. When there are many, a
finding says so. `VACUUM` deletes both.

S3 Tables doesn't show single files, so this isn't available there. AWS removes unused ones itself.

## Iceberg version 3

What would change for a table of version 2, which engines can read and write version 3, and since when
that was checked.

## Parquet files

**Parquet** opens a file or folder by its path. For a folder it lists the Parquet files in it and in all
folders further down, by their names: those that end in `.parquet`, `.parq` or `.pq`. It stops at 1,000 files
or after 15 seconds, and says so. **Folder by folder** shows one level at a time, with every kind of file.

A table's files open from its Files page. For a file, the page shows row
groups and, for each column, its type, limits, nulls, size, compression and encodings. It also shows
page indexes, bloom filters, and which parts of the file can be skipped when you look for a value.

**Inside the file** draws its parts where they really are: the header, the row groups, the indexes and the
footer. Point at one to see its size. Click a row group to see its columns drawn the same way.

Each column has **Details**: whether it can have nulls, what its definition and repetition levels mean, and where
its dictionary, data and indexes start.

## SQL

Off at first. [Setup](setup.md#the-sql-page) says how to turn it on. One `SELECT` at a time, on up to 10
tables from the library, with up to 1,000 rows and 120 seconds.

## Tasks

Everything slow runs in the background. **Tasks** shows the progress of each, and can cancel it. Choose
a kind or a state to find one. Those that
are completed or cancelled take one line. The log says what a task did, what it found and how long it took.
