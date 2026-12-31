"""Tests for opening files and folders, locally and on S3."""

import io

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from moto.server import ThreadedMotoServer

from tablesleuth.services import parquet
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.parquet import places
from tablesleuth.services.storage import LocationRules, aws, iceberg_io


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An allowed folder, which is called /lake."""
    lake = tmp_path / "lake"
    lake.mkdir()
    rules = LocationRules.parse(f"/lake={lake}")
    for module in (places, iceberg_io):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return lake


async def test_a_file_is_described(folder):
    pq.write_table(pa.table({"a": [1, 2, 3]}), folder / "a.parquet", row_group_size=2)
    found = await parquet.look("/lake/a.parquet")
    assert (found.kind, found.path, found.rows) == ("file", "/lake/a.parquet", 3)
    assert found.bytes == (folder / "a.parquet").stat().st_size
    assert [group.rows for group in found.row_groups] == [2, 1]
    assert found.columns[0].largest == "3"
    assert found.written_by.startswith("parquet-cpp-arrow")

    assert (await parquet.look("/lake/a.parquet", group=1)).columns[0].smallest == "3"
    with pytest.raises(NotFoundError, match="no such row group"):
        await parquet.look("/lake/a.parquet", group=2)


async def test_a_folder_is_listed(folder, monkeypatch):
    for name in ("b.parquet", "_SUCCESS", ".hidden", "a.txt"):
        (folder / name).write_bytes(b"12345")
    (folder / "day=1").mkdir()
    found = await parquet.look("/lake/")
    assert [(each.name, each.path, each.bytes) for each in found.entries] == [
        ("day=1", "/lake/day=1", None),
        ("a.txt", "/lake/a.txt", 5),
        ("b.parquet", "/lake/b.parquet", 5),
    ]
    assert (found.folders, found.files, found.bytes, found.hidden) == (1, 2, 10, 2)
    assert found.table is None

    monkeypatch.setattr(places, "ENTRIES_SHOWN", 1)
    found = await parquet.look("/lake")
    assert (len(found.entries), found.files) == (1, 2)


@pytest.mark.parametrize(("inside", "table"), [("_delta_log", "delta"), ("metadata", "iceberg")])
async def test_the_folder_of_a_table_is_recognized(folder, inside, table):
    (folder / "t" / inside).mkdir(parents=True)
    assert (await parquet.look("/lake/t")).table == table


async def test_what_cannot_be_opened(folder, tmp_path):
    (folder / "x.csv").write_text("a,b\n1,2\n")
    (tmp_path / "other.parquet").touch()
    for path, error, message in (
        ("/lake/none.parquet", NotFoundError, "no file or folder"),
        ("/lake/x.csv", ConnectionFailedError, "not a whole Parquet file"),
        ("/lake/../other.parquet", ConnectionFailedError, "outside the folders"),
        ("https://example.com/x", ConnectionFailedError, "Only local folders and S3"),
    ):
        with pytest.raises(error, match=message):
            await parquet.look(path)


@pytest.fixture
def s3(monkeypatch):
    """An S3 with a bucket called "lake"."""
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    endpoint = "http://{}:{}".format(*server.get_host_and_port())
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    found = {"s3.endpoint": endpoint, "s3.region": "us-east-1"}
    monkeypatch.setattr(iceberg_io, "s3_defaults", lambda given: aws.s3_defaults(given) | found)
    client = boto3.client("s3", region_name="us-east-1", endpoint_url=endpoint)
    client.create_bucket(Bucket="lake")
    yield client
    server.stop()


async def test_names_on_s3_are_taken_as_they_are(s3):
    data = io.BytesIO()
    pq.write_table(pa.table({"a": [1]}), data)
    names = ["a b%20c.parquet", "q?x=1#y.parquet"]
    for name in names:
        s3.put_object(Bucket="lake", Key=f"in/{name}", Body=data.getvalue())
    found = await parquet.look("s3://lake/in")
    assert [each.path for each in found.entries] == [f"s3://lake/in/{name}" for name in names]
    for each in found.entries:
        assert (await parquet.look(each.path)).rows == 1
    assert (await parquet.look("s3a://lake")).folders == 1
    with pytest.raises(NotFoundError):
        await parquet.look("s3://lake/other")
