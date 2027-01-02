# Five additions after 1.0.16

- **Status:** approved 2027-01-02
- **Goal:** say more about why a table is slow or large, and what to do about it.
- One pull request for each. Each sets its own version. No release until it is asked for.

All of them only read. What was tried on the test tables is marked with "tried".

## 1.0.17: Which columns are fast to search

- [x] For each column: how many data files a search for one value has to open, on average, and how much data that is
- [x] It goes by the smallest and largest values that the table's metadata has for each file, and by its partitions.
  A file without limits always has to be opened, and one with only nulls never
- [x] Iceberg's metadata also has the size of each column. Delta's has not
- [x] On the **Schema** page, for the current version and for every other whose files were listed. Sorted by a click

Worked out while the files are listed, which reads the same metadata, and kept with the list. Tried: in
`delta/clustered` it is 2 of 38 files for `id`, and all 38 for `other`.

## 1.0.18: What expiring old Iceberg snapshots would free

- [x] The files that only old snapshots use and their size, in the overview as for Delta
- [x] How much of that the table's own settings would free now. The finding about old snapshots says it too
- [x] This reads the manifests of every snapshot, each once. Past a limit it isn't done by an inspection, and the page
  says so

Tried: in `v2_compacted` the old snapshots have 70 KB, and the current one 9 KB.

Checked: Spark expired the old snapshots of copies of seven test tables, and deleted exactly the files that this had
named before.

## 1.0.19: Problems in Iceberg's metadata

- [x] Finding: too many manifests for the number of files, with the command that rewrites them
- [x] Finding: columns without limits, which no search can skip files for. Iceberg only has them for the first 100
  columns unless the table says otherwise, and Delta for the first 32

Tried: `v2_maintained` has 17 manifests for one data file.

Checked with Spark: a table with 103 columns has limits for 100 in Iceberg, and one with 36 has them for 32 in Delta,
though never for boolean and binary columns. Rewriting the 17 manifests leaves two, one of them for deletes.

## 1.0.20: Which rows changed between two versions

- [x] On **Compare**: how many rows were added and removed, and some of each
- [x] With columns that identify a row, also which ones changed, and in which columns
- [x] It only runs when asked, and says first how much it reads. That is less than planned: DuckDB can read only the
      files that differ, unless the schemas or deletes mean that the same files can have other rows

Checked with 16 test tables: for each pair of versions, the numbers are those of comparing all rows of both.

## 1.0.21: Commands for Athena

- [x] Findings about an Iceberg table in Glue show the command for Athena beside the one for Spark, where there is one:
  `OPTIMIZE … REWRITE DATA USING BIN_PACK` and `VACUUM`
- [x] They say where the two differ: Athena's `VACUUM` goes by settings of its own, and also deletes unused files

Only for tables of version 2, because Athena works on no others, and only for names that AWS explains how to write.

## Left out

- **Running any of these commands.** TableSleuth only reads
- **A grade for a table.** It would hide the numbers that the findings show
- **Schedules and alerts,** as decided in `tasks/m7-plan.md`
- **Iceberg v4,** which is not adopted yet, and **DuckLake**
- As issues for later: an MCP server (#154), and limits for a single table (#155)
