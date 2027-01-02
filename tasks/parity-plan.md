# What 0.6.1 showed and 1.0 did not

- **Status:** everything below was chosen 2027-01-01, after a comparison of 0.6.1's guides, screenshots and
  source with 1.0
- **Goal:** nothing useful that 0.6.1 showed is missing in 1.0

Each part is one pull request, and sets its own version.

## 1.0.13 Versions in detail

- [x] The history opens a version, and shows what its writer recorded: what it added and removed, the engine,
  and the id of the query
- [x] The deleted rows of each version and their share, in the history, comparisons and speed tests

## 1.0.14 More speed tests (issue #42)

- [x] Count the different values of a column
- [x] Smallest, largest and average of a column
- [x] Your own query on both versions. It goes through the same checks as the SQL page, and is only offered
  when that page is turned on

## 1.0.15 Schema, file sizes and Delta's upkeep

- [x] The columns of any version, not only of the current one
- [x] Iceberg's field ids
- [x] How many files of a version are in each range of sizes. A click filters the list
- [x] For Delta: the size of files that only old versions use, and the commits since the last checkpoint, also
  when they are no problem

## 1.0.16 Inside a Parquet file, and samples

- [ ] How much smaller compression made each column
- [ ] A drawing of the file: header, row groups with their columns, indexes and footer, at their real places
- [ ] For each column: whether it can have nulls, its definition and repetition levels with what they mean, and
  where its dictionary, data and indexes start
- [ ] Samples: how many rows to read, and which columns to show

## Left out on purpose

- **Read amplification:** 0.6.1 divided the number of files by the number of data files. Speed tests measure it
- **Scan efficiency and peak memory:** DuckDB counts rows after the filter, so the first would be wrong
- The terminal interface, the commands, GizmoSQL, and editing configuration files in the browser
