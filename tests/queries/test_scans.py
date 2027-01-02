"""Reads the test tables with DuckDB, and checks the rows against what Spark says about them."""

import json
import re
import shutil
import threading
from datetime import datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from moto.server import ThreadedMotoServer

from tablesleuth.schemas.tables import PathSource
from tablesleuth.services.connections import ConnectionFailedError, catalogs
from tablesleuth.services.queries import duck, scans
from tablesleuth.services.samples import rows
from tablesleuth.services.storage import LocationRules, aws, iceberg_io
from tablesleuth.services.tables import check as check_module
from tablesleuth.services.tables import open as open_module
from tablesleuth.services.tables import open_table
from tests.parquet.test_footer import _write_encrypted

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"
EXPECTED = {
    name: answer
    for file in TABLES.glob("expected-*.json")
    for name, answer in json.loads(file.read_text(encoding="utf-8")).items()
}
# PyIceberg can't open the second one at all.
READABLE = sorted(set(EXPECTED) - {"iceberg/v2_data_elsewhere", "iceberg/v3_variant"})


@pytest.fixture
def allow(monkeypatch):
    """Allow one folder, under the name that the test tables record."""

    def use(folder):
        rules = LocationRules.parse(f"/fixtures={folder}")
        for module in (scans, iceberg_io, open_module, check_module, catalogs):
            monkeypatch.setattr(module, "rules", lambda: rules)
        return rules

    return use


async def _open(path):
    opened = await open_table(PathSource(kind="path", path=path))
    assert opened.table is not None, opened.report.problems
    return opened.table


async def _read(scan, count=100, names=None):
    connection = duck.open_for(scan, scans.rules())
    return await duck.run(connection, lambda opened: rows.read_rows(opened, scan, count, names), 60)


def _versions(name):
    answer = EXPECTED[name]
    if "snapshots" in answer:
        return {each["id"]: each for each in answer["snapshots"]}
    return answer["versions"]


def _numbers(found, name):
    index = [column.name for column in found.columns].index(name)
    return [int(row[index]) for row in found.rows]


@pytest.mark.parametrize("name", READABLE)
async def test_every_version_has_the_rows_that_spark_read(allow, monkeypatch, name):
    monkeypatch.setattr(rows, "CELLS", 10_000_000)
    allow(TABLES)
    table = await _open(f"/fixtures/{name}")
    for version, answer in _versions(name).items():
        ids = _numbers(await _read(scans.scan_table(table, version), 100_000), "id")
        assert (len(ids), sum(ids)) == (answer["rows"], answer["sum_id"]), version


async def test_no_more_rows_and_columns_than_wanted(allow, tmp_path, monkeypatch):
    allow(tmp_path)
    table = pa.table({f"c{index}": range(150) for index in range(5)})
    pq.write_table(table, tmp_path / "a.parquet")
    monkeypatch.setattr(rows, "COLUMNS", 3)
    found = await _read(scans.scan_file("/fixtures/a.parquet", None, None))
    assert _numbers(found, "c0") == list(range(100))
    assert ([column.name for column in found.columns], found.more_columns) == (
        ["c0", "c1", "c2"],
        2,
    )
    # With more rows there are fewer columns.
    monkeypatch.setattr(rows, "CELLS", 280)
    found = await _read(scans.scan_file("/fixtures/a.parquet", None, None), 140)
    assert (len(found.rows), len(found.columns), found.more_columns) == (140, 2, 3)


async def test_only_the_chosen_columns_are_read(allow, tmp_path):
    allow(tmp_path)
    table = pa.table({"a": range(20), 'say "hi"': range(20, 40), "c": range(20)})
    pq.write_table(table, tmp_path / "a.parquet")
    scan = scans.scan_file("/fixtures/a.parquet", None, None)
    found = await _read(scan, 10, ['say "hi"', "a"])
    assert [column.name for column in found.columns] == ['say "hi"', "a"]
    assert (found.rows[0], len(found.rows), found.more_columns) == (["20", "0"], 10, 0)
    for name in ("missing", "a + 1", 'a" , "c'):
        with pytest.raises(ConnectionFailedError, match="One of these columns is not there"):
            await _read(scan, 10, ["a", name])


async def test_values_keep_every_digit(allow, tmp_path):
    allow(tmp_path)
    table = pa.table(
        {
            "big": [2**60, None],
            "price": pa.array([Decimal("1.50"), Decimal("-0.01")]),
            "at": pa.array([0, 1], pa.timestamp("us", "UTC")),
            "nanos": pa.array([1, 0], pa.timestamp("ns")),
            "bytes": [b"\xff\x00a", b""],
            "list": [[1, None], []],
            "struct": [{"x": "y"}, None],
            'say "hi"; --': ["é" * 200, "é" * 201],
            "text": ["", "NULL"],
        }
    )
    pq.write_table(table, tmp_path / "a.parquet")
    found = await _read(scans.scan_file("/fixtures/a.parquet", None, None))
    first, second = found.rows
    assert first[:3] == ["1152921504606846976", "1.50", "1970-01-01 00:00:00+00"]
    assert first[3] == "1970-01-01 00:00:00.000000001"
    assert first[4:] == [r"\xFF\x00a", "[1, NULL]", "{'x': y}", "é" * 200, ""]
    assert second[:3] == [None, "-0.01", "1970-01-01 00:00:00.000001+00"]
    assert second[4:] == ["", "[]", None, "é" * 200 + "…", "NULL"]
    assert found.columns[7].name == 'say "hi"; --'
    assert found.columns[1].type == "DECIMAL(3,2)"
    assert (datetime.now(found.read_at.tzinfo) - found.read_at).total_seconds() < 60


async def test_only_the_named_file_is_read(allow, tmp_path):
    allow(tmp_path)
    folder = tmp_path / "day=1"
    folder.mkdir()
    for name in ("a[1].parquet", "a1.parquet", "a%20b.parquet"):
        pq.write_table(pa.table({"name": [name]}), folder / name)
    for name in ("a[1].parquet", "a%20b.parquet"):
        found = await _read(scans.scan_file(f"/fixtures/day=1/{name}", None, None))
        # Without a column "day", because the file has none.
        assert ([column.name for column in found.columns], found.rows) == (["name"], [[name]])
    with pytest.raises(ConnectionFailedError, match="doesn't exist"):
        await _read(scans.scan_file("/fixtures/day=1/*.parquet", None, None))


async def test_geometry_is_named_but_not_shown(allow, tmp_path):
    allow(tmp_path)
    path = tmp_path / "a.parquet"
    duck.duckdb.connect().execute(
        f"COPY (SELECT 'POINT(1 2)'::GEOMETRY AS place, 7 AS id) TO '{path.as_posix()}'"
    )
    found = await _read(scans.scan_file("/fixtures/a.parquet", None, None))
    assert [column.can_show for column in found.columns] == [False, True]
    assert found.columns[0].type.startswith("GEOMETRY")
    assert found.rows == [[None, "7"]]


@pytest.mark.parametrize("plaintext_footer", [False, True])
async def test_an_encrypted_file(allow, tmp_path, plaintext_footer):
    allow(tmp_path)
    (tmp_path / "a.parquet").write_bytes(_write_encrypted(plaintext_footer))
    with pytest.raises(ConnectionFailedError, match="can't read these rows"):
        await _read(scans.scan_file("/fixtures/a.parquet", None, None))


async def test_what_is_not_a_whole_file(allow, tmp_path, caplog):
    allow(tmp_path)
    (tmp_path / "secret-name.parquet").write_bytes(b"PAR1 something else PAR1")
    with pytest.raises(ConnectionFailedError, match="can't read these rows") as error:
        await _read(scans.scan_file("/fixtures/secret-name.parquet", None, None))
    assert "secret-name" not in str(error.value)
    assert "DuckDB failed: Error" in caplog.text


async def test_the_log_has_no_values(allow, tmp_path, caplog):
    allow(tmp_path)
    connection = duck.open_for(duck.Scan("", [], tmp_path.as_posix()), scans.rules())
    with pytest.raises(ConnectionFailedError, match="can't read these rows") as error:
        await duck.run(connection, lambda opened: opened.execute("SELECT 'my value'::INTEGER"), 60)
    assert "my value" not in f"{error.value} {caplog.text}"
    assert "ConversionException" in caplog.text


async def test_a_link_out_of_the_allowed_folders(allow, tmp_path):
    lake = tmp_path / "lake"
    lake.mkdir()
    rules = allow(lake)
    pq.write_table(pa.table({"a": [1]}), tmp_path / "outside.parquet")
    try:
        (lake / "link.parquet").symlink_to(tmp_path / "outside.parquet")
    except OSError:
        pytest.skip("Windows needs extra rights to create links")
    connection = duck.open_for(duck.Scan("", [], lake.as_posix()), rules)
    with pytest.raises(duck.duckdb.PermissionException):
        connection.execute("FROM read_parquet(?)", [(lake / "link.parquet").as_posix()])
    connection.close()


async def test_files_outside_the_folder_of_a_moved_table(allow):
    allow(TABLES)
    name = "iceberg/v2_data_elsewhere"
    table = await _open(f"/fixtures/{name}")
    [version] = _versions(name)
    with pytest.raises(ConnectionFailedError, match="not in the table's own folder"):
        await _read(scans.scan_table(table, version))


async def test_a_table_cannot_lead_out_of_the_allowed_folders(allow, tmp_path):
    """A Delta table names a file next to the allowed folder, which exists and has rows."""
    lake = tmp_path / "lake"
    shutil.copytree(TABLES / "delta/clustering", lake / "t")
    allow(lake)
    table = await _open("/fixtures/t")
    outside = tmp_path / "outside.parquet"
    shutil.copy(next((lake / "t").glob("*.parquet")), outside)
    for log in (lake / "t/_delta_log").glob("*.json"):
        text = log.read_text(encoding="utf-8")
        text = re.sub(r'"path":"[^"]+\.parquet"', f'"path":"{outside.as_uri()}"', text)
        log.write_text(text, encoding="utf-8")
    with pytest.raises(ConnectionFailedError) as error:
        await _read(scans.scan_table(table, "1"))
    assert "outside.parquet" not in str(error.value)


async def test_a_connection_is_locked(allow, tmp_path):
    allow(tmp_path / "lake")
    (tmp_path / "lake").mkdir()
    (tmp_path / "other.csv").write_text("a\n1\n")
    scan = duck.Scan("", [], (tmp_path / "lake").as_posix())
    connection = duck.open_for(scan, scans.rules())
    for statement in (
        f"FROM read_text('{(tmp_path / 'other.csv').as_posix()}')",
        f"FROM read_text('{(tmp_path / 'lake').as_posix()}/../other.csv')",
        "FROM read_text('http://127.0.0.1:9/x')",
        f"ATTACH '{(tmp_path / 'x.db').as_posix()}'",
        "SET enable_external_access = true",
        "SET memory_limit = '9GB'",
        "INSTALL spatial",
    ):
        with pytest.raises(duck.duckdb.Error):
            connection.execute(statement)
    connection.close()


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
        "AWS_SECRET_ACCESS_KEY": "it's a secret",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(aws, "bucket_region", lambda _: "us-east-1")
    found = {"s3.endpoint": endpoint, "s3.region": "us-east-1"}
    for module in (iceberg_io, duck):
        monkeypatch.setattr(module, "s3_defaults", lambda given: aws.s3_defaults(given) | found)
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="lake")
    yield client
    server.stop()


async def test_empty_settings_do_not_hide_the_credentials(s3):
    s3.put_object(Bucket="lake", Key="x", Body=b"")
    empty = {"s3.access-key-id": "", "s3.secret-access-key": "", "s3.session-token": ""}
    statement = duck._secret(duck.Scan("", [], "s3://lake/x", empty))
    assert "KEY_ID 'testing', SECRET 'it''s a secret'" in statement
    reader = iceberg_io.ReadOnlyFileIO(empty)
    reader.fs_by_scheme("s3", "lake")
    assert reader.properties["s3.secret-access-key"] == "it's a secret"


async def test_a_catalog_with_its_own_role_is_refused():
    with pytest.raises(ConnectionFailedError, match="its own AWS role"):
        duck._secret(duck.Scan("", [], "s3://lake/x", {"s3.role-arn": "arn"}))


async def test_rows_on_s3(s3):
    for file in (TABLES / "delta/clustering").rglob("*"):
        if file.is_file():
            s3.upload_file(
                str(file), "lake", f"t/{file.relative_to(TABLES / 'delta/clustering').as_posix()}"
            )
    table = await _open("s3://lake/t")
    assert len((await _read(scans.scan_table(table, "3"))).rows) == 100

    name = next((TABLES / "delta/clustering").glob("*.parquet")).name
    s3.copy_object(Bucket="lake", Key="in/a b?[1].parquet", CopySource=f"lake/t/{name}")
    found = await _read(scans.scan_file("s3a://lake/in/a b?[1].parquet", None, None))
    assert len(found.rows) == 50
    with pytest.raises(ConnectionFailedError, match="doesn't exist"):
        await _read(scans.scan_file("s3://lake/in/none.parquet", None, None))


@pytest.fixture
def other_server():
    """A server that nothing should ask. Returns what it was asked."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)

        do_HEAD = do_GET  # noqa: N815

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, asked
    server.shutdown()


@pytest.mark.parametrize("name", ["delta/clustering", "iceberg/v2_branches"])
async def test_a_path_cannot_choose_another_server(s3, other_server, tmp_path, name):
    """Older DuckDB took settings from the end of an S3 address, and a table names its files."""
    port, asked = other_server
    settings = f"?s3_endpoint=127.0.0.1:{port}&s3_use_ssl=false&s3_url_style=path"
    with pytest.raises(ConnectionFailedError):
        await _read(scans.scan_file(f"s3://lake/a.parquet{settings}", None, None))
    root = TABLES / name
    for file in root.rglob("*"):
        if not file.is_file():
            continue
        key = file.relative_to(root).as_posix()
        content = file.read_bytes()
        if name.startswith("delta") and file.suffix == ".json":
            text = re.sub(
                r'"path":"([^"]+\.parquet)"',
                lambda found: f'"path":"s3://lake/t/{found[1]}{quote(settings)}"',
                content.decode(),
            )
            content = text.encode()
        if file.name.endswith(".metadata.json"):
            text = content.decode().replace(f"/fixtures/{name}", "s3://lake/t")
            content = re.sub(r'(snap-[^"]+\.avro)', rf"\1{settings}", text).encode()
        s3.put_object(Bucket="lake", Key=f"t/{key}", Body=content)
    if name.startswith("delta"):
        scan = duck.Scan("delta_scan(?, version = ?)", ["s3://lake/t", 1], "s3://lake/t")
    else:
        newest = max((root / "metadata").glob("*.metadata.json"), key=_number).name
        location = f"s3://lake/t/metadata/{newest}"
        scan = duck.Scan("iceberg_scan(?)", [location], location)
    with pytest.raises(ConnectionFailedError):
        await _read(scan)
    assert asked == []


def _number(file):
    return int(re.sub(r"\D", "", file.name.split("-")[0].split(".")[0]))


async def test_free_sql_only_reaches_the_buckets_of_its_tables(s3, allow, tmp_path):
    allow(tmp_path)
    for bucket in ("second", "other"):
        s3.create_bucket(Bucket=bucket)
    file = next((TABLES / "delta/clustering").glob("*.parquet"))
    for bucket in ("lake", "second", "other"):
        s3.upload_file(str(file), bucket, "a.parquet")
    chosen = [duck.Scan("", [], f"s3://{bucket}/a.parquet") for bucket in ("lake", "second")]
    connection = duck.open_for_all(chosen, scans.rules())
    for path in ("s3://lake/a.parquet", "s3a://second/a.parquet"):
        assert connection.execute(f"SELECT count(*) FROM '{path}'").fetchall() == [(50,)]
    for statement in (
        "FROM 's3://other/a.parquet'",
        "COPY (SELECT 1) TO 's3://other/b.parquet'",
        f"FROM read_text('{(tmp_path / 'x').as_posix()}')",
        "SET lock_configuration = false",
    ):
        with pytest.raises(duck.duckdb.Error):
            connection.execute(statement)
    connection.close()
    assert [each["Key"] for each in s3.list_objects_v2(Bucket="other")["Contents"]] == ["a.parquet"]


async def test_one_bucket_can_not_have_two_sign_ins(s3, allow, tmp_path):
    allow(tmp_path)
    found = [
        duck.Scan("", [], "s3://lake/x", {"s3.access-key-id": key, "s3.secret-access-key": "x"})
        for key in ("a", "b")
    ]
    with pytest.raises(ConnectionFailedError, match="sign in differently"):
        duck.open_for_all(found, scans.rules())


def test_arguments_are_written_as_values():
    scan = duck.Scan("f(?, version = ?, name = '%s')", ["it's?", 5], "")
    assert duck.written_out(scan) == "f('it''s?', version = 5, name = '%s')"
