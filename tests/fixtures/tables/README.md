# Test tables

Small Iceberg and Delta tables written by Spark 4.1.4 (Iceberg 1.12.0, Delta 4.5.0).
`expected-iceberg.json` and `expected-delta.json` hold the row counts, `id` sums and file
counts that Spark read back for every snapshot, so other engines can be checked against them.

| Table | What it covers |
|---|---|
| `iceberg/v1_copy_on_write` | Format v1, with a delete that rewrote a file |
| `iceberg/v2_position_deletes` | Position deletes in two rounds, with an append between them |
| `iceberg/v2_equality_deletes` | An equality delete, then a deleted id added back |
| `iceberg/v2_evolved` | Added and renamed columns, changed partitioning |
| `iceberg/v3_deletion_vectors` | Deletion vectors in Puffin files |
| `delta/deletion_vectors` | Delta deletion vectors |
| `delta/cleaned_log` | Commits 0 to 2 removed after a checkpoint |

The Iceberg metadata records paths under `/fixtures`, so reading these from the repository
also exercises path mapping. That is deliberate.

To rebuild, put the three jars named in `make_fixtures.sh` in a folder, then run it once for
`iceberg` and once for `delta` against an empty output folder:

    bash make_fixtures.sh <jar folder> <output folder> make_fixtures.py iceberg

Snapshot ids change on every rebuild, so replace the tables and expected files together.
