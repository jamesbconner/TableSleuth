"""Write the M0 test tables with Spark and record what Spark reads back.

Usage: make_fixtures.py GROUP, one of those at the end of this file. They can run at the same time.

Runs inside the Spark container. Output goes to /fixtures: one folder per table
plus expected-<group>.json, which the DuckDB checks compare against.
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql.types import LongType, StructField, StructType

ROOT = Path("/fixtures")
MOR = (
    "'write.delete.mode'='merge-on-read','write.update.mode'='merge-on-read',"
    "'write.merge.mode'='merge-on-read'"
)

spark = (
    SparkSession.builder.master("local[4]")
    .config(
        "spark.sql.extensions",
        "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions,"
        "io.delta.sql.DeltaSparkSessionExtension",
    )
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    .config("spark.sql.catalog.ice", "org.apache.iceberg.spark.SparkCatalog")
    .config("spark.sql.catalog.ice.type", "hadoop")
    .config("spark.sql.catalog.ice.warehouse", str(ROOT))
    .config("spark.sql.shuffle.partitions", "2")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")
sql = spark.sql
expected: dict[str, dict] = {}


def rows(lo: int, hi: int) -> str:
    return (
        "SELECT id, concat('c', cast(id % 5 AS string)) AS category, "
        f"cast(id * 1.5 AS double) AS amount FROM range({lo}, {hi}, 1, 2)"
    )


def answer(df) -> dict:
    r = df.selectExpr("count(*) n", "sum(id) s").first()
    return {"rows": r.n, "sum_id": r.s}


def iceberg(name: str, version: int, extra: str = "", partition: str = "") -> str:
    table = f"ice.iceberg.{name}"
    sql(
        f"CREATE TABLE {table} (id BIGINT, category STRING, amount DOUBLE) USING iceberg "
        f"{partition} TBLPROPERTIES ('format-version'='{version}'{extra})"
    )
    return table


def record_iceberg(name: str) -> None:
    table = f"ice.iceberg.{name}"
    snaps = [
        {
            "id": str(s.snapshot_id),
            "operation": s.operation,
            **answer(spark.read.option("versionAsOf", str(s.snapshot_id)).table(table)),
        }
        for s in sql(f"SELECT * FROM {table}.snapshots ORDER BY committed_at").collect()
    ]
    files = {
        str(r.content): r.n
        for r in sql(f"SELECT content, count(*) n FROM {table}.files GROUP BY content").collect()
    }
    expected[f"iceberg/{name}"] = {
        **answer(spark.table(table)),
        "snapshots": snaps,
        "files_by_content": files,
    }


def record_delta(name: str, versions: list[int]) -> None:
    path = str(ROOT / "delta" / name)
    df = spark.read.format("delta").load(path)
    expected[f"delta/{name}"] = {
        **answer(df),
        "live_files": len(df.inputFiles()),
        "versions": {
            str(v): answer(spark.read.format("delta").option("versionAsOf", v).load(path))
            for v in versions
        },
    }


def add_equality_delete(t: str) -> None:
    jvm = spark.sparkContext._jvm
    jt = jvm.org.apache.iceberg.spark.Spark3Util.loadIcebergTable(spark._jsparkSession, t)
    ids = [5, 50, 500, 1500, 999999]
    staging = ROOT / "eq-delete-staging"
    id_field = StructField("id", LongType(), False, {"parquet.field.id": 1})
    spark.createDataFrame([(i,) for i in ids], StructType([id_field])).coalesce(1).write.parquet(
        str(staging)
    )
    delete_path = Path(jt.location()) / "data" / "eq-delete-0.parquet"
    shutil.move(next(staging.glob("*.parquet")), delete_path)
    shutil.rmtree(staging)
    field_ids = spark.sparkContext._gateway.new_array(jvm.int, 1)
    field_ids[0] = 1
    delete_file = (
        jvm.org.apache.iceberg.FileMetadata.deleteFileBuilder(jt.spec())
        .ofEqualityDeletes(field_ids)
        .withPath(str(delete_path))
        .withFormat("PARQUET")
        .withFileSizeInBytes(delete_path.stat().st_size)
        .withRecordCount(len(ids))
        .build()
    )
    jt.newRowDelta().addDeletes(delete_file).commit()
    sql(f"REFRESH TABLE {t}")


def make_iceberg() -> None:
    t = iceberg("v1_copy_on_write", 1)
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"INSERT INTO {t} {rows(1000, 2000)}")
    sql(f"DELETE FROM {t} WHERE id < 10")
    record_iceberg("v1_copy_on_write")

    t = iceberg("v2_position_deletes", 2, "," + MOR)
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"INSERT INTO {t} {rows(1000, 2000)}")
    sql(f"DELETE FROM {t} WHERE id % 100 = 0")
    sql(f"INSERT INTO {t} {rows(2000, 2500)}")
    sql(f"DELETE FROM {t} WHERE id % 100 = 1")
    record_iceberg("v2_position_deletes")

    t = iceberg("v2_evolved", 2, partition="PARTITIONED BY (category)")
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"ALTER TABLE {t} ADD COLUMN note STRING")
    sql(f"ALTER TABLE {t} RENAME COLUMN amount TO total")
    sql(f"ALTER TABLE {t} ADD PARTITION FIELD bucket(4, id)")
    sql(f"INSERT INTO {t} SELECT *, 'new' FROM ({rows(1000, 2000)})")
    record_iceberg("v2_evolved")

    t = iceberg("v3_deletion_vectors", 3, "," + MOR)
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"INSERT INTO {t} {rows(1000, 2000)}")
    sql(f"DELETE FROM {t} WHERE id % 100 = 0")
    sql(f"DELETE FROM {t} WHERE id % 100 = 1")
    record_iceberg("v3_deletion_vectors")

    # Spark never writes equality deletes (Flink does), so commit one through the
    # Iceberg Java library. The delete file is ordinary Parquet with a field id.
    t = iceberg("v2_equality_deletes", 2)
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"INSERT INTO {t} {rows(1000, 2000)}")
    add_equality_delete(t)
    sql(f"INSERT INTO {t} {rows(5, 6)}")  # re-added after the delete, so it must survive
    record_iceberg("v2_equality_deletes")


def make_delta() -> None:
    p = ROOT / "delta/deletion_vectors"
    sql(
        f"CREATE TABLE delta.`{p}` (id BIGINT, category STRING, amount DOUBLE) USING delta "
        "TBLPROPERTIES ('delta.enableDeletionVectors'='true')"
    )
    sql(f"INSERT INTO delta.`{p}` {rows(0, 1000)}")
    sql(f"INSERT INTO delta.`{p}` {rows(1000, 2000)}")
    sql(f"DELETE FROM delta.`{p}` WHERE id % 100 = 0")
    record_delta("deletion_vectors", [1, 2, 3])

    # Delta drops old commits when it writes a checkpoint. Backdate the early commits so
    # that happens now rather than after the 30-day default.
    p = ROOT / "delta/cleaned_log"
    sql(
        f"CREATE TABLE delta.`{p}` (id BIGINT, category STRING, amount DOUBLE) USING delta "
        "TBLPROPERTIES ('delta.checkpointInterval'='3',"
        "'delta.logRetentionDuration'='interval 1 days',"
        "'delta.deletedFileRetentionDuration'='interval 1 days',"
        "'delta.enableDeletionVectors'='false')"
    )
    for i in range(4):
        sql(f"INSERT INTO delta.`{p}` {rows(i * 100, (i + 1) * 100)}")
    old = time.time() - 40 * 86400
    for i, f in enumerate(sorted((p / "_delta_log").iterdir())):
        if f.is_file():
            os.utime(f, (old + i, old + i))
    for i in range(4, 8):
        sql(f"INSERT INTO delta.`{p}` {rows(i * 100, (i + 1) * 100)}")
    time.sleep(1)
    commits = sorted(int(f.stem) for f in (p / "_delta_log").glob("*.json") if f.stem.isdigit())
    record_delta("cleaned_log", [max(commits)])
    expected["delta/cleaned_log"]["commits_on_disk"] = commits


def make_iceberg_features() -> None:
    t = "ice.iceberg.v3_variant"
    sql(
        f"CREATE TABLE {t} (id BIGINT, details VARIANT) USING iceberg "
        "TBLPROPERTIES ('format-version'='3')"
    )
    sql(f"INSERT INTO {t} SELECT id, parse_json(concat('{{\"n\":', id, '}}')) FROM range(0, 200)")
    record_iceberg("v3_variant")
    expected["iceberg/v3_variant"]["sum_n"] = sql(
        f"SELECT sum(variant_get(details, '$.n', 'bigint')) s FROM {t}"
    ).first()["s"]

    # Rows written before the column existed get the default, which only the metadata holds.
    t = iceberg("v3_default_values", 3)
    sql(f"INSERT INTO {t} {rows(0, 100)}")
    ice = spark._jvm.org.apache.iceberg
    table = ice.spark.Spark3Util.loadIcebergTable(spark._jsparkSession, t)
    table.updateSchema().addColumn(
        "level", ice.types.Types.IntegerType.get(), ice.expressions.Expressions.lit(7)
    ).commit()
    sql(f"REFRESH TABLE {t}")
    sql(f"INSERT INTO {t} SELECT id, 'c', 1.0, 1 FROM range(100, 200)")
    record_iceberg("v3_default_values")
    expected["iceberg/v3_default_values"]["sum_level"] = sql(
        f"SELECT sum(level) s FROM {t}"
    ).first()["s"]

    t = iceberg("v2_data_elsewhere", 2, f",'write.data.path'='{ROOT}/iceberg/elsewhere'")
    sql(f"INSERT INTO {t} {rows(0, 200)}")
    record_iceberg("v2_data_elsewhere")


def delta(name: str, columns: str, properties: str = "", extra: str = "") -> str:
    table = f"delta.`{ROOT / 'delta' / name}`"
    sql(
        f"CREATE TABLE {table} ({columns}) USING delta {extra} "
        f"TBLPROPERTIES ('delta.enableDeletionVectors'='false'{properties})"
    )
    return table


def make_delta_features() -> None:
    plain = "id BIGINT, category STRING, amount DOUBLE"

    t = delta("clustering", plain, extra="CLUSTER BY (category)")
    for i in range(3):
        sql(f"INSERT INTO {t} {rows(i * 100, (i + 1) * 100)}")
    sql(f"OPTIMIZE {t}")
    record_delta("clustering", [1, 3, 4])

    t = delta("row_tracking", plain, ",'delta.enableRowTracking'='true'")
    sql(f"INSERT INTO {t} {rows(0, 100)}")
    sql(f"UPDATE {t} SET amount = 0 WHERE id < 10")
    record_delta("row_tracking", [1, 2])

    t = delta("type_widening", "id INT, amount FLOAT", ",'delta.enableTypeWidening'='true'")
    sql(f"INSERT INTO {t} SELECT cast(id AS int), cast(id AS float) FROM range(0, 100)")
    sql(f"ALTER TABLE {t} ALTER COLUMN id TYPE BIGINT")
    sql(f"ALTER TABLE {t} ALTER COLUMN amount TYPE DOUBLE")
    sql(f"INSERT INTO {t} SELECT id + 5000000000, 1.0 FROM range(0, 100)")
    record_delta("type_widening", [1, 4])

    t = delta("variant", "id BIGINT, details VARIANT")
    sql(f"INSERT INTO {t} SELECT id, parse_json(concat('{{\"n\":', id, '}}')) FROM range(0, 100)")
    record_delta("variant", [1])

    t = delta(
        "v2_checkpoints",
        plain,
        ",'delta.checkpointPolicy'='v2','delta.checkpointInterval'='2'",
    )
    for i in range(5):
        sql(f"INSERT INTO {t} {rows(i * 100, (i + 1) * 100)}")
    record_delta("v2_checkpoints", [1, 5])

    t = delta("column_mapping", plain, ",'delta.columnMapping.mode'='name'")
    sql(f"INSERT INTO {t} {rows(0, 100)}")
    sql(f"ALTER TABLE {t} RENAME COLUMN category TO kind")
    sql(f"ALTER TABLE {t} DROP COLUMN amount")
    sql(f"INSERT INTO {t} SELECT id, 'new' FROM range(100, 200)")
    record_delta("column_mapping", [1, 4])

    t = delta(
        "timestamp_ntz",
        "id BIGINT, at TIMESTAMP_NTZ",
        ",'delta.feature.vacuumProtocolCheck'='supported'",
    )
    sql(f"INSERT INTO {t} SELECT id, timestamp_ntz '2026-01-01 00:00:00' FROM range(0, 100)")
    record_delta("timestamp_ntz", [1])


def make_delta_partitions() -> None:
    t = delta(
        "partitioned",
        "id BIGINT, region STRING, day DATE",
        ",'delta.columnMapping.mode'='name'",
        "PARTITIONED BY (region, day)",
    )
    values = "SELECT id, {region} AS region, {day} AS day FROM range({lo}, {hi}, 1, 1)"
    first = {"region": "'north east'", "day": "DATE'2026-01-31'", "lo": 0, "hi": 100}
    second = {"region": "CAST(NULL AS STRING)", "day": "DATE'2026-02-01'", "lo": 100, "hi": 150}
    sql(f"INSERT INTO {t} {values.format(**first)}")
    sql(f"INSERT INTO {t} {values.format(**second)}")
    sql(f"ALTER TABLE {t} RENAME COLUMN region TO area")
    sql(f"ALTER TABLE {t} SET TBLPROPERTIES ('delta.enableDeletionVectors'='true')")
    sql(f"DELETE FROM {t} WHERE id < 10")
    record_delta("partitioned", [1, 2, 5])
    found = sql(f"SELECT area, CAST(day AS STRING) AS day, count(*) AS rows FROM {t} GROUP BY 1, 2")
    expected["delta/partitioned"]["partitions"] = [row.asDict() for row in found.collect()]


def make_iceberg_branches() -> None:
    t = "ice.iceberg.v2_branches"
    sql(
        f"CREATE TABLE {t} (id BIGINT, address STRUCT<city: STRING, zip: INT>, "
        "tags ARRAY<STRUCT<name: STRING>>) USING iceberg PARTITIONED BY (truncate(100, id)) "
        "TBLPROPERTIES ('format-version'='2', 'comment'='Made for tests')"
    )
    values = (
        "SELECT id, named_struct('city', 'Oslo', 'zip', 1) AS address, "
        "array(named_struct('name', 'a')) AS tags{extra} FROM range({lo}, {hi}, 1, 1)"
    )
    sql(f"INSERT INTO {t} {values.format(extra='', lo=0, hi=100)}")
    sql(f"ALTER TABLE {t} CREATE TAG `first load` RETAIN 365 DAYS")
    sql(f"ALTER TABLE {t} ADD COLUMN note STRING COMMENT 'Free text'")
    sql(f"INSERT INTO {t} {values.format(extra=', NULL', lo=100, hi=200)}")
    sql(
        f"ALTER TABLE {t} CREATE BRANCH audit RETAIN 30 DAYS "
        "WITH SNAPSHOT RETENTION 3 SNAPSHOTS 7 DAYS"
    )
    sql(f"INSERT INTO {t}.branch_audit {values.format(extra=', NULL', lo=200, hi=250)}")
    # The schema is now the first one again, and Iceberg gives it the same number.
    sql(f"ALTER TABLE {t} DROP COLUMN note")
    sql(f"INSERT INTO {t} {values.format(extra='', lo=300, hi=400)}")
    # A change that no snapshot has yet.
    sql(f"ALTER TABLE {t} ALTER COLUMN address.zip TYPE BIGINT")
    sql(f"ALTER TABLE {t} RENAME COLUMN address.city TO town")
    record_iceberg("v2_branches")
    expected["iceberg/v2_branches"]["refs"] = [
        {"name": r.name, "type": r.type, "snapshot_id": str(r.snapshot_id)}
        for r in sql(f"SELECT * FROM {t}.refs ORDER BY name").collect()
    ]


def make_iceberg_compaction() -> None:
    """Many small files with deletes, then the command that TableSleuth suggests."""
    t = iceberg("v2_compacted", 2, "," + MOR + ",'write.delete.granularity'='file'")
    sql(f"INSERT INTO {t} SELECT /*+ REPARTITION(24, id) */ * FROM ({rows(0, 2400)})")
    sql(f"DELETE FROM {t} WHERE id % 5 = 0")
    sql(
        "CALL ice.system.rewrite_data_files(table => 'iceberg.v2_compacted', "
        "options => map('delete-file-threshold', '1', 'remove-dangling-deletes', 'true'))"
    )
    record_iceberg("v2_compacted")


def make_delta_compaction() -> None:
    """Many small files with deletes, then the commands that TableSleuth suggests."""
    t = f"delta.`{ROOT}/delta/compacted`"
    sql(
        f"CREATE TABLE {t} (id BIGINT, category STRING, amount DOUBLE) USING delta "
        "TBLPROPERTIES ('delta.enableDeletionVectors'='true')"
    )
    sql(f"INSERT INTO {t} SELECT /*+ REPARTITION(24, id) */ * FROM ({rows(0, 2400)})")
    sql(f"DELETE FROM {t} WHERE id % 5 = 0")
    # OPTIMIZE has nothing left to do after this, because it merges the files too.
    sql(f"REORG TABLE {t} APPLY (PURGE)")
    sql(f"OPTIMIZE {t}")
    record_delta("compacted", [1, 2, 3])


def make_iceberg_maintenance() -> None:
    """Old snapshots, old statistics and an equality delete, then what TableSleuth suggests."""
    # Everything is old at once, except what a branch or tag keeps.
    keep = ",'history.expire.max-snapshot-age-ms'='1'"
    t = iceberg("v2_maintained", 2, keep)
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"INSERT INTO {t} {rows(1000, 2000)}")
    add_equality_delete(t)
    sql(f"INSERT INTO {t} {rows(5, 6)}")  # re-added after the delete, so it must survive
    sql("CALL ice.system.compute_table_stats(table => 'iceberg.v2_maintained')")
    sql(f"ALTER TABLE {t} CREATE TAG first RETAIN 36500 DAYS")
    for i in range(12):
        sql(f"INSERT INTO {t} {rows(5000 + 100 * i, 5100 + 100 * i)}")
        if i == 5:
            sql(f"ALTER TABLE {t} CREATE BRANCH audit WITH SNAPSHOT RETENTION 3 SNAPSHOTS")
    call = "CALL ice.system.{}(table => 'iceberg.v2_maintained'{})"
    options = ", options => map('delete-file-threshold', '1', 'remove-dangling-deletes', 'true')"
    sql(call.format("rewrite_data_files", options))
    sql(call.format("compute_table_stats", ""))
    sql(call.format("expire_snapshots", ""))
    record_iceberg("v2_maintained")


def make_iceberg_upgrade() -> None:
    """A table with position deletes that becomes v3."""
    t = iceberg("v3_upgraded", 2, f",{MOR}")
    sql(f"INSERT INTO {t} {rows(0, 1000)}")
    sql(f"DELETE FROM {t} WHERE id % 50 = 0")
    sql(f"ALTER TABLE {t} SET TBLPROPERTIES ('format-version'='3')")
    # Only in the first file, so that the second keeps its old delete file.
    sql(f"DELETE FROM {t} WHERE id < 100 AND id % 7 = 0")
    record_iceberg("v3_upgraded")
    numbers = [r._row_id for r in sql(f"SELECT _row_id, id FROM {t}").collect()]
    expected["iceberg/v3_upgraded"] |= {
        "numbered_rows": len({number for number in numbers if number is not None}),
        "delete_files": sorted(
            r.file_format for r in sql(f"SELECT file_format FROM {t}.delete_files").collect()
        ),
    }


def make_delta_maintenance() -> None:
    """Orders that wear off and unused files, then the commands that TableSleuth suggests."""
    # Small, so that a small table has many files after OPTIMIZE.
    for name in ("maxFileSize", "minFileSize"):
        spark.conf.set(f"spark.databricks.delta.optimize.{name}", "8000")
    for name in ("minCubeSize.threshold", "targetCubeSize"):
        spark.conf.set(f"spark.databricks.delta.optimize.clustering.mergeStrategy.{name}", "8000")
    spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "false")

    def fill(t: str, lo: int) -> None:
        # Mixed up, so that every file has ids from the whole range.
        sql(
            f"INSERT INTO {t} SELECT /*+ REPARTITION(6) */ id, id % 97 AS other, "
            f"sha2(cast(id AS STRING), 256) AS text FROM range({lo}, 4000, 2, 2)"
        )

    for name, layout, optimize in (
        ("z_ordered", "", " ZORDER BY (id, other)"),
        ("clustered", " CLUSTER BY (id)", ""),
    ):
        t = f"delta.`{ROOT}/delta/{name}`"
        sql(
            f"CREATE TABLE {t} (id BIGINT, other BIGINT, text STRING) USING delta{layout} "
            "TBLPROPERTIES ('delta.deletedFileRetentionDuration'='interval 0 hours', "
            "'delta.enableDeletionVectors'='false')"
        )
        fill(t, 0)
        sql(f"OPTIMIZE {t}{optimize}")
        fill(t, 1)
        sql(f"UPDATE {t} SET other = 0 WHERE id = 5")
        sql(f"DELETE FROM {t} WHERE id = 6")
        sql(f"OPTIMIZE {t}{optimize}")
        sql(f"VACUUM {t}")
        last = sql(f"DESCRIBE HISTORY {t}").selectExpr("max(version) v").first().v
        record_delta(name, [last])


GROUP = sys.argv[1]
{
    "iceberg": make_iceberg,
    "delta": make_delta,
    "iceberg-features": make_iceberg_features,
    "iceberg-branches": make_iceberg_branches,
    "iceberg-maintenance": make_iceberg_maintenance,
    "iceberg-upgrade": make_iceberg_upgrade,
    "iceberg-compaction": make_iceberg_compaction,
    "delta-compaction": make_delta_compaction,
    "delta-maintenance": make_delta_maintenance,
    "delta-features": make_delta_features,
    "delta-partitions": make_delta_partitions,
}[GROUP]()
for crc in (ROOT / GROUP.split("-")[0]).rglob(".*.crc"):
    crc.unlink()
(ROOT / f"expected-{GROUP}.json").write_text(json.dumps(expected, indent=2) + "\n")
spark.stop()
