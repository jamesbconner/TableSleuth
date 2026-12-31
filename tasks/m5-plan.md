# M5: Findings and dashboard

- **Status:** approved 2026-12-30, with all three decisions
- **Goal:** say what is wrong with a table, how sure that is and what fixes it, and keep track of it.
- **Done when:** compacting a table and inspecting it again resolves its small-files finding by itself.

Trends over time, scheduled inspections, files that no snapshot uses, and Iceberg v3 readiness are M7.
Speed tests are M6.

## What you will see

- **Findings tab** on a table: what is wrong, worst first. Each has the numbers behind it, the limit it
  crossed, why it matters, and a command to copy. TableSleuth never runs it.
- **Open, resolved and dismissed.** A finding resolves itself when a complete inspection no longer sees
  it, and opens again if it returns. You can dismiss one with a note, and restore it.
- **Dashboard** as the first page: open findings of all tables, what changed lately, and running tasks.
- **Limits** that you can change, for all tables. The next inspection uses them.

## What was measured

Reading only, on the nine library tables, one Delta table on S3 and the Delta test tables.

| Question | Result |
|---|---|
| Is counting small files enough? | **No.** One table has 142 files, all small, but each is alone in its partition, so compaction can't merge any. The Delta table is the same: 150 small files in 142 partitions |
| Which tables would gain from compaction? | Two of the nine. By estimate, 2,000 files would become about 80, and 2,520 about 160 |
| Why does S3 Tables report a successful compaction with small files left? | For the table seen here, because of its partitions. AWS did what it could |
| Is "no statistics files" worth a warning? | No. None of the nine has any, so each would get the same warning |
| Can delta-rs list files that a cleanup would remove? | Yes, in 0.1 seconds on S3 and without writing. On the table with deletion vectors, where 0.6 called live files waste, it rightly finds none |
| Does Iceberg's compaction merge every small file by default? | **No.** It skips groups of fewer than five files. In Spark, 4 partitions with 3 files each stayed at 12 files. With `min-input-files` at 2, 4 were left |
| Does delta-rs stop listing unused files once `VACUUM` has deleted them? | **No.** It goes by the log, so the list is compared with what is in storage |
| Can worn-off order be judged by counting files? | **No.** New files are often few and large. After as much unsorted data was added as there was, 13% of the files overlapped, but half of the data. So it counts by size |
| Does Z-order put every column in order? | **No.** Spark leaves a column with few different values spread out, so the best column decides |
| Can Z-order or clustering be judged without reading rows? | Yes, from each file's smallest and largest values. For most columns of the Delta table, nearly every file could hold a middle value, so a filter skips nothing |

## The findings

**Every table**

| Finding | When | Suggests |
|---|---|---|
| Small files | Merging within partitions would remove at least half of the files, and at least 10 | Compaction |
| Partitions too small | Most partitions hold less than one small file's worth of data | Coarser partitions. Says that compaction won't help |
| Uneven partitions | One partition holds many times the usual amount of data | A look at the partitioning |
| Deleted rows build up | Many rows are deleted but still stored, or many delete files apply to a partition | Compaction with deletes. Deletion vectors count by rows, not by files |

**Iceberg**

| Finding | When | Suggests |
|---|---|---|
| Equality deletes | Any are left | Compaction. PyIceberg can't read the rows of these tables, and the draft of v4 stops new ones |
| Many old snapshots | Many are older than the table's own limit | Expiring them, except those that a branch or tag keeps |
| Outdated statistics | There are statistics files, but for an old snapshot | Computing them again |
| S3 Tables maintenance | A job failed, or is off | What AWS says about it |

**Delta**

| Finding | When | Suggests |
|---|---|---|
| Unused files | Files past the retention time, listed by delta-rs | `VACUUM`, with the table's own retention time |
| Long log since the last checkpoint | More commits than the table's own interval explains | A checkpoint |
| Clustering has worn off | The table has clustering or Z-order columns, but most files overlap in them | `OPTIMIZE`, in the form that fits the table |
| Costly changes | Updates and deletes rewrote far more rows than they changed | Deletion vectors |

A table without statistics files gets a line in the Overview, not a finding.

## Rules

- **Never guess.** A rule that lacks a number doesn't run, and the tab says which and why.
- Only a complete inspection resolves a finding. A partial one proves nothing.
- Three levels: high, medium and low. The level comes from the numbers and the limits, not from the rule.
- Commands use the table's own name and are for Spark. For S3 Tables the text says that AWS does it.
- Each limit has a default with its reason in the code, starting from 0.6's where that makes sense.

## Design

- One small module per rule in `services/findings/`. A rule gets facts and returns findings. It reads
  nothing itself, so tests need no table.
- Rules run as the last step of an inspection, on the file list it just read.
- Two new tables: `findings`, unique by table, rule and subject such as a partition, and `app_settings`
  for the limits.
- A table that is created again under the same name starts with new findings, as its history does.

## Pull requests

1. [x] **Findings.** The tab, the states, and the four rules for every table.
2. [x] **Iceberg rules,** with S3 Tables and statistics files.
3. [x] **Delta rules.** Removes the 0.6 findings code and what is left of `formats/`.
4. [ ] **Dashboard and limits.**

## Decisions

1. **Limits for all tables, or for each table?** For all tables. Dismissing covers the
   exceptions, and limits for one table can be added later.
2. **Is the dashboard the first page?** Yes. Tables stays one click away.
3. **Is a dismissed finding hidden for good?** Until you restore it, or until it gets worse
   by a level. Otherwise a small problem that you accepted could grow unseen.

## Risks

- **Too many findings make all of them worthless.** Each rule is tried on the real tables before it goes
  in. With the limits above, six of the nine have none about files.
- **The estimate after compaction is only an estimate.** Engines differ, and the page says so.
- **Real tables with problems are rare here.** They cover small files and small partitions. New
  Spark test tables cover the rest, such as uneven partitions, worn-off clustering and a compaction that resolves.
- **The level of a finding is a judgement.** That is why its numbers and limit are always shown.
