# Test tables

Small Iceberg and Delta tables written by Spark 4.1.4 (Iceberg 1.12.0, Delta 4.5.0).
The `expected-*.json` files hold the row counts, `id` sums and file
counts that Spark read back for every snapshot, so other engines can be checked against them.

| Table | What it covers |
|---|---|
| `iceberg/v1_copy_on_write` | Format v1, with a delete that rewrote a file |
| `iceberg/v2_position_deletes` | Position deletes in two rounds, with an append between them |
| `iceberg/v2_equality_deletes` | An equality delete, then a deleted id added back |
| `iceberg/v2_evolved` | Added and renamed columns, changed partitioning |
| `iceberg/v2_compacted` | 24 small files, a delete, and the compaction that TableSleuth suggests |
| `iceberg/v2_maintained` | Old snapshots, old statistics and an equality delete, then the commands that TableSleuth suggests |
| `iceberg/v2_branches` | A branch, a tag, nested columns, a column added and dropped again, and a schema change without a snapshot |
| `iceberg/v3_deletion_vectors` | Deletion vectors in Puffin files |
| `iceberg/v3_upgraded` | Position deletes in v2, then an upgrade to v3 and a delete that touches only one of the files |
| `iceberg/v2_data_elsewhere` | Data files in `iceberg/elsewhere`, outside the table's folder |
| `iceberg/v3_default_values` | A column added with a default value |
| `iceberg/v3_variant` | A variant column, which PyIceberg 0.12.0 can't open |
| `delta/compacted` | The same for Delta |
| `delta/clustered`, `delta/z_ordered` | Files put in order, mixed up by later writes, put in order again, then `VACUUM` |
| `delta/clustering` | Liquid clustering, after `OPTIMIZE` |
| `delta/column_mapping` | A renamed and a dropped column |
| `delta/partitioned` | Partition columns, one renamed, a null and a space in the values, and a deletion vector for only one of the files |
| `delta/row_tracking` | Row tracking, with an update |
| `delta/timestamp_ntz` | Timestamps without a time zone, and the vacuum protocol check |
| `delta/type_widening` | `INT` to `BIGINT` and `FLOAT` to `DOUBLE` |
| `delta/v2_checkpoints` | Checkpoints in the v2 form |
| `delta/variant` | A variant column |
| `delta/deletion_vectors` | Delta deletion vectors |
| `delta/cleaned_log` | Commits 0 to 2 removed after a checkpoint |

The Iceberg metadata records paths under `/fixtures`, so reading these from the repository
also exercises path mapping. That is deliberate.

To rebuild, put the three jars named in `make_fixtures.sh` in a folder, then run it for each of
`iceberg`, `delta`, `iceberg-features`, `iceberg-branches`, `delta-features`, `delta-partitions`, `iceberg-compaction`, `iceberg-maintenance`, `iceberg-upgrade`, `delta-compaction` and `delta-maintenance`,
against an empty output folder:

    bash make_fixtures.sh <jar folder> <output folder> make_fixtures.py iceberg

Snapshot ids change on every rebuild, so replace the tables and expected files together.
