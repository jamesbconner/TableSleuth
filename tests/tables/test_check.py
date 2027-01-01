"""Checks the compatibility report against what Spark says about the test tables."""

import contextlib
import json
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

import boto3
import pytest
from moto import mock_aws
from moto.server import ThreadedMotoServer
from pyiceberg.catalog.sql import SqlCatalog

from tablesleuth.schemas.tables import CatalogSource, PathSource
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError, catalogs
from tablesleuth.services.inspection import preview
from tablesleuth.services.storage import LocationRules, aws, iceberg_io
from tablesleuth.services.tables import check as check_module
from tablesleuth.services.tables import check_table
from tablesleuth.services.tables import open as open_module

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"
EXPECTED = {
    name: answer
    for file in TABLES.glob("expected-*.json")
    for name, answer in json.loads(file.read_text(encoding="utf-8")).items()
}
DELTA = sorted(name for name in EXPECTED if name.startswith("delta/"))
ICEBERG = sorted(name for name in EXPECTED if name.startswith("iceberg/"))


@pytest.fixture
def allow(monkeypatch):
    """Allow one folder, under the name that the test tables record."""

    def use(folder):
        rules = LocationRules.parse(f"/fixtures={folder}")
        for module in (iceberg_io, open_module, check_module, catalogs):
            monkeypatch.setattr(module, "rules", lambda: rules)

    use(TABLES)
    return use


async def _check(path):
    return await check_table(PathSource(kind="path", path=path))


@pytest.mark.parametrize("name", DELTA)
async def test_delta_tables_match_spark(allow, name):
    report = await _check(f"/fixtures/{name}/")
    assert (report.result, report.format, report.problems) == ("readable", "delta", [])
    assert (report.files, report.rows) == (EXPECTED[name]["live_files"], EXPECTED[name]["rows"])
    assert report.last_writer.startswith("Apache-Spark/")
    assert report.bytes > 0


def test_every_checked_delta_feature_has_a_table():
    used = set()
    for name in DELTA:
        for log in (TABLES / name / "_delta_log").glob("*.json"):
            for line in log.read_text(encoding="utf-8").splitlines():
                protocol = json.loads(line).get("protocol", {})
                used.update(protocol.get("readerFeatures", []))
                if protocol.get("minReaderVersion") == 2:
                    used.add("columnMapping")
    assert used == check_module.CHECKED_DELTA_FEATURES


@pytest.mark.parametrize("name", ICEBERG)
async def test_iceberg_tables_match_spark(allow, name):
    version = (TABLES / name / "metadata/version-hint.text").read_text().strip()
    report = await _check(f"/fixtures/{name}/metadata/v{version}.metadata.json")
    assert report.format == "iceberg"
    if name == "iceberg/v3_variant":
        assert report.result == "unreadable"
        assert report.problems == [
            "It has a column of type variant, which PyIceberg can't read yet"
        ]
        return
    answer = EXPECTED[name]
    deletes = set(answer["files_by_content"]) != {"0"}
    assert report.files == answer["files_by_content"]["0"]
    assert report.rows == (None if deletes else answer["rows"])
    assert report.last_writer == "spark 4.1.4"
    equality = name == "iceberg/v2_equality_deletes"
    assert ("Equality deletes" in report.features) == equality
    assert report.result == ("limited" if equality else "readable")


async def test_a_folder_opens_the_newest_metadata(allow):
    report = await _check("/fixtures/iceberg/v2_evolved")
    assert (report.files, report.features) == (25, ["Changed partitioning"])
    assert report.result == "limited"
    assert "without a catalog" in report.problems[0]


@pytest.fixture
def copy(tmp_path, allow):
    """Copy a test table to where a test may change it."""

    def use(name):
        shutil.copytree(TABLES / name, tmp_path / name)
        allow(tmp_path)
        return tmp_path / name

    return use


async def test_two_newest_metadata_files_are_not_guessed(copy):
    metadata = copy("iceberg/v2_evolved") / "metadata"
    for name in ("00010-aaaa", "00010-bbbb"):
        shutil.copy(metadata / "v1.metadata.json", metadata / f"{name}.metadata.json")
    report = await _check("/fixtures/iceberg/v2_evolved")
    assert report.result == "unreadable"
    assert "more than one newest" in report.problems[0]


def _edit(file, change):
    lines = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    for line in lines:
        change(line)
    file.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")


@pytest.mark.parametrize(
    ("feature", "problem"),
    [
        ("somethingNew", "It uses somethingNew, which delta-rs can't read yet"),
        # delta-rs opens this one, but no test table proves that it is right.
        ("typeWidening-preview", "It uses typeWidening-preview, which TableSleuth can't read yet"),
    ],
)
async def test_unchecked_delta_features_are_refused(copy, feature, problem):
    log = copy("delta/variant") / "_delta_log"
    for checksum in log.glob("*.crc"):
        checksum.unlink()

    def add(line):
        if "protocol" in line:
            line["protocol"]["readerFeatures"].append(feature)
            line["protocol"]["writerFeatures"].append(feature)

    _edit(log / f"{0:020}.json", add)
    report = await _check("/fixtures/delta/variant")
    assert (report.result, report.problems, report.rows) == ("unreadable", [problem], None)


async def test_a_log_without_its_start_is_refused(copy):
    # delta-rs opens this one, and would only count the files that later commits added.
    (copy("delta/clustering") / "_delta_log" / f"{0:020}.json").unlink()
    report = await _check("/fixtures/delta/clustering")
    assert (report.result, report.files) == ("unreadable", None)


async def test_missing_statistics_are_not_counted_as_zero(copy):
    def drop(line):
        line.get("add", {}).pop("stats", None)

    _edit(copy("delta/variant") / "_delta_log" / f"{1:020}.json", drop)
    report = await _check("/fixtures/delta/variant")
    assert (report.result, report.files, report.rows) == ("limited", 4, None)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"format-version": 9}, "format version 9"),
        ({"schemas": "x"}, "damaged"),
        ({"properties": {"encryption.key-id": "k"}}, "encrypted"),
    ],
)
async def test_unusual_iceberg_metadata_is_refused(copy, change, problem):
    file = copy("iceberg/v3_default_values") / "metadata/v1.metadata.json"
    _edit(file, lambda line: line.update(change))
    report = await _check("/fixtures/iceberg/v3_default_values/metadata/v1.metadata.json")
    assert report.result == "unreadable"
    assert problem in report.problems[0]


async def test_types_without_a_test_table_are_named(copy):
    def change(line):
        line["schemas"][-1]["fields"][2]["type"] = "timestamp_ns"

    file = copy("iceberg/v3_default_values") / "metadata/v1.metadata.json"
    _edit(file, change)
    report = await _check("/fixtures/iceberg/v3_default_values/metadata/v1.metadata.json")
    assert report.result == "limited"
    assert report.problems == [
        "Column amount has the type timestamp_ns, which has not been checked yet"
    ]


async def test_other_paths(allow):
    for path in ("/fixtures/iceberg", "/fixtures/missing"):
        with pytest.raises(NotFoundError):
            await _check(path)
    with pytest.raises(ConnectionFailedError, match="doesn't exist"):
        await _check("/fixtures/iceberg/v2_evolved/metadata/v99.metadata.json")
    with pytest.raises(ConnectionFailedError, match="outside the folders"):
        await _check("/etc")


@pytest.fixture
def hostile(copy, tmp_path, monkeypatch):
    """A table in two catalogs that names a class to read it. Importing that would run code."""
    (tmp_path / "planted_reader.py").write_text("class Reader: pass")
    monkeypatch.syspath_prepend(tmp_path)
    file = copy("iceberg/v2_evolved") / "metadata/v6.metadata.json"
    properties = {"py-io-impl": "planted_reader.Reader"}
    _edit(file, lambda line: line["properties"].update(properties))
    location = "/fixtures/iceberg/v2_evolved/metadata/v6.metadata.json"

    monkeypatch.setenv("PYICEBERG_HOME", str(tmp_path))
    (tmp_path / ".pyiceberg.yaml").write_text(
        "catalog:\n  sqlite:\n    type: sql\n    uri: sqlite:////fixtures/c.db\n"
        "  glue:\n    type: glue\n    client.region: us-east-1\n"
    )
    SqlCatalog("sqlite", uri=f"sqlite:///{(tmp_path / 'c.db').as_posix()}").close()
    with contextlib.closing(sqlite3.connect(tmp_path / "c.db")) as database, database:
        database.execute(
            "INSERT INTO iceberg_tables (catalog_name, table_namespace, table_name, "
            "metadata_location) VALUES ('sqlite', 'dev', 't', ?)",
            [location],
        )
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        glue = boto3.client("glue", region_name="us-east-1")
        glue.create_database(DatabaseInput={"Name": "dev"})
        parameters = {"table_type": "ICEBERG", "metadata_location": location}
        for name, values in (("t", parameters), ("hive", {}), ("other", {"table_type": "HUDI"})):
            glue.create_table(
                DatabaseName="dev",
                TableInput={"Name": name, "Parameters": values, "StorageDescriptor": {}},
            )
        yield


async def _in_catalog(catalog, table):
    return await check_table(
        CatalogSource(kind="catalog", catalog=catalog, namespace=["dev"], table=table)
    )


@pytest.mark.parametrize("catalog", ["sqlite", "glue"])
async def test_a_table_in_a_catalog_cannot_choose_its_reader(hostile, catalog):
    report = await _in_catalog(catalog, "t")
    assert (report.result, report.files) == ("readable", 25)
    assert "planted_reader" not in sys.modules


async def test_what_a_catalog_lacks(hostile):
    for name in ("hive", "other"):
        with pytest.raises(NotFoundError, match="not an Iceberg or Delta table"):
            await _in_catalog("glue", name)
    for catalog in ("glue", "sqlite"):
        with pytest.raises(NotFoundError, match="no such table"):
            await _in_catalog(catalog, "missing")
    with pytest.raises(NotFoundError, match="no catalog named other"):
        await _in_catalog("other", "t")


@pytest.fixture
def delta_in_glue(tmp_path, monkeypatch):
    """Register a Delta table in Glue, as different engines do."""
    monkeypatch.setenv("PYICEBERG_HOME", str(tmp_path))
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")

    def configure(more=""):
        (tmp_path / ".pyiceberg.yaml").write_text(
            f"catalog:\n  glue:\n    type: glue\n    client.region: us-east-1\n{more}"
        )

    def register(name, parameters, storage):
        boto3.client("glue", region_name="us-east-1").create_table(
            DatabaseName="dev",
            TableInput={"Name": name, "Parameters": parameters, "StorageDescriptor": storage},
        )

    configure()
    register.configure = configure
    with mock_aws():
        boto3.client("glue", region_name="us-east-1").create_database(DatabaseInput={"Name": "dev"})
        yield register


async def test_delta_tables_in_glue(allow, delta_in_glue):
    place = "/fixtures/delta/partitioned"
    spark, athena = {"spark.sql.sources.provider": "delta"}, {"table_type": "DELTA"}
    delta_in_glue("spark", spark, {"Location": f"{place}/"})
    delta_in_glue("athena", athena, {"Location": place})
    # What Spark leaves when Hive could not read the table.
    made_up = {"Location": "/x/t-__PLACEHOLDER__", "SerdeInfo": {"Parameters": {"path": place}}}
    delta_in_glue("made_up", spark, made_up)
    for name in ("spark", "athena", "made_up"):
        assert await _in_catalog("glue", name) == await _check(place)

    delta_in_glue("nowhere", spark, {})
    with pytest.raises(NotFoundError, match="doesn't say where"):
        await _in_catalog("glue", "nowhere")
    delta_in_glue("deleted", spark, {"Location": "/fixtures/delta/missing"})
    delta_in_glue("other_format", spark, {"Location": "/fixtures/iceberg/v2_evolved"})
    for name in ("deleted", "other_format"):
        with pytest.raises(NotFoundError, match="no Delta table where the catalog says"):
            await _in_catalog("glue", name)
    delta_in_glue("not_allowed", spark, {"Location": "/etc"})
    with pytest.raises(ConnectionFailedError, match="outside the folders"):
        await _in_catalog("glue", "not_allowed")


async def test_delta_tables_are_read_with_the_sign_in_of_their_catalog(
    allow, delta_in_glue, monkeypatch
):
    delta_in_glue("t", {"table_type": "delta"}, {"Location": "/fixtures/delta/partitioned"})
    delta_in_glue.configure("    s3.role-arn: arn\n")
    with pytest.raises(ConnectionFailedError, match="its own AWS role"):
        await _in_catalog("glue", "t")

    delta_in_glue.configure("    client.access-key-id: theirs\n    s3.session-token: ''\n")
    source = CatalogSource(kind="catalog", catalog="glue", namespace=["dev"], table="t")
    table = (await check_module.open_table(source)).table
    assert table.properties["client.access-key-id"] == "theirs"
    assert "theirs" not in repr(table)

    monkeypatch.setattr(aws, "bucket_region", lambda _: "us-east-1")
    own = {"client.access-key-id": "theirs", "client.secret-access-key": "secret"}
    options = aws.delta_options("s3://lake/t", {**own, "s3.session-token": ""})
    assert (options["AWS_ACCESS_KEY_ID"], options["AWS_SECRET_ACCESS_KEY"]) == ("theirs", "secret")
    assert "AWS_SESSION_TOKEN" not in options
    assert aws.delta_options("s3://lake/t")["AWS_ACCESS_KEY_ID"] not in ("", "theirs")


async def _s3(name):
    return await _check(f"s3://lake/{name}")


@pytest.fixture
def s3(monkeypatch):
    """An S3 with two test tables. delta-rs finds it through AWS's own variable."""
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    endpoint = "http://{}:{}".format(*server.get_host_and_port())
    for name, value in {
        "AWS_ENDPOINT_URL": endpoint,
        "AWS_ALLOW_HTTP": "true",
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(aws, "bucket_region", lambda _: "us-east-1")
    # Arrow, which PyIceberg reads with, doesn't know that variable.
    found = {"s3.endpoint": endpoint, "s3.region": "us-east-1"}
    monkeypatch.setattr(iceberg_io, "s3_defaults", lambda given: aws.s3_defaults(given) | found)
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="lake")
    for name in ("delta/clustering", "iceberg/v2_evolved"):
        for file in (TABLES / name).rglob("*"):
            if file.is_file():
                key = file.relative_to(TABLES).as_posix()
                client.upload_file(str(file), "lake", key)
    yield
    server.stop()


async def test_tables_on_s3(s3):
    assert (await _s3("delta/clustering")).rows == 300
    assert (await _s3("iceberg/v2_evolved")).files == 25
    with pytest.raises(NotFoundError):
        await _s3("other")


async def _preview(name):
    return await preview(PathSource(kind="path", path=f"/fixtures/{name}"))


def _written_at(ms):
    return datetime.fromtimestamp(ms / 1000, UTC)


async def test_the_preview_of_a_delta_table(allow):
    found = await _preview("delta/type_widening")
    newest = max((TABLES / "delta/type_widening/_delta_log").glob("*.json"))
    lines = map(json.loads, newest.read_text(encoding="utf-8").splitlines())
    [info] = [line["commitInfo"] for line in lines if "commitInfo" in line]
    assert found.changed_at == _written_at(info["timestamp"])
    assert found.report == await _check("/fixtures/delta/type_widening")
    assert [(each.path, each.type) for each in found.columns][:1] == [("id", "long")]


async def test_the_preview_of_an_iceberg_table(allow):
    found = await _preview("iceberg/v2_evolved/metadata/v6.metadata.json")
    file = TABLES / "iceberg/v2_evolved/metadata/v6.metadata.json"
    metadata = json.loads(file.read_text(encoding="utf-8"))
    [current] = [
        each
        for each in metadata["snapshots"]
        if each["snapshot-id"] == metadata["current-snapshot-id"]
    ]
    [schema] = [
        each for each in metadata["schemas"] if each["schema-id"] == metadata["current-schema-id"]
    ]
    assert found.changed_at == _written_at(current["timestamp-ms"])
    assert found.report.files == 25
    assert [each.path for each in found.columns] == [each["name"] for each in schema["fields"]]


async def test_the_preview_of_a_table_that_was_never_written_to(copy):
    def empty(line):
        line.update({"snapshots": [], "snapshot-log": [], "refs": {}})
        line["current-snapshot-id"] = -1

    _edit(copy("iceberg/v2_evolved") / "metadata/v6.metadata.json", empty)
    found = await _preview("iceberg/v2_evolved/metadata/v6.metadata.json")
    assert (found.changed_at, found.report.rows) == (None, 0)
    assert found.columns


async def test_the_preview_of_an_unreadable_table_says_why(copy):
    metadata = copy("iceberg/v2_evolved") / "metadata"
    for name in ("00010-aaaa", "00010-bbbb"):
        shutil.copy(metadata / "v1.metadata.json", metadata / f"{name}.metadata.json")
    found = await _preview("iceberg/v2_evolved")
    assert (found.report.result, found.changed_at, found.columns) == ("unreadable", None, [])
    assert found.report.problems
    with pytest.raises(NotFoundError):
        await _preview("missing")


@pytest.mark.parametrize(
    ("recorded", "total"),
    [
        ("0", 0),
        (str(2**63 - 1), 2**63 - 1),
        # No table is that large, and the database has no room for it.
        (str(2**63), None),
        ("9" * 5000, None),
        ("-1", None),
        ("many", None),
    ],
)
def test_a_total_that_cannot_be_true_is_unknown(recorded, total):
    assert check_module.summary_total({"total-records": recorded}, "records") == total
