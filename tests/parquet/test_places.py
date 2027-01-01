"""Tests for opening files and folders, locally and on S3."""

import io
from types import SimpleNamespace

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from botocore import UNSIGNED
from moto.server import ThreadedMotoServer

from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.parquet import places, under
from tablesleuth.services.storage import LocationRules, aws, folders, iceberg_io


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An allowed folder, which is called /lake."""
    lake = tmp_path / "lake"
    lake.mkdir()
    rules = LocationRules.parse(f"/lake={lake}")
    for module in (places, folders, iceberg_io):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return lake


async def test_a_file_is_described(folder):
    pq.write_table(pa.table({"a": [1, 2, 3]}), folder / "a.parquet", row_group_size=2)
    found = await places.look("/lake/a.parquet")
    assert (found.kind, found.path, found.rows) == ("file", "/lake/a.parquet", 3)
    assert found.bytes == (folder / "a.parquet").stat().st_size
    assert [group.rows for group in found.row_groups] == [2, 1]
    assert found.columns[0].largest == "3"
    assert found.written_by.startswith("parquet-cpp-arrow")

    assert (await places.look("/lake/a.parquet", group=1)).columns[0].smallest == "3"
    with pytest.raises(NotFoundError, match="no such row group"):
        await places.look("/lake/a.parquet", group=2)


async def test_a_folder_is_listed(folder, monkeypatch):
    for name in ("b.parquet", "_SUCCESS", ".hidden", "a.txt"):
        (folder / name).write_bytes(b"12345")
    (folder / "day=1").mkdir()
    found = await places.look("/lake/")
    assert [(each.name, each.path, each.bytes) for each in found.entries] == [
        ("day=1", "/lake/day=1", None),
        ("a.txt", "/lake/a.txt", 5),
        ("b.parquet", "/lake/b.parquet", 5),
    ]
    assert (found.folders, found.files, found.bytes, found.hidden) == (1, 2, 10, 2)
    assert found.table is None

    monkeypatch.setattr(places, "ENTRIES_SHOWN", 1)
    found = await places.look("/lake")
    assert (len(found.entries), found.files) == (1, 2)


def _make(folder, *names):
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"12345")


async def test_files_are_found_in_every_folder_below(folder):
    _make(folder, "b.parquet", "y=1/m=2/a.parquet", "y=1/c.PARQ", "y=2/notes.txt", "y=2/000000_0")
    _make(folder, "_tmp/x.parquet", "y=1/.part.parquet", "y=1/_SUCCESS")
    found = await places.look("/lake/", deep=True)
    assert [(each.name, each.path, each.bytes) for each in found.entries] == [
        ("b.parquet", "/lake/b.parquet", 5),
        ("y=1/c.PARQ", "/lake/y=1/c.PARQ", 5),
        ("y=1/m=2/a.parquet", "/lake/y=1/m=2/a.parquet", 5),
    ]
    assert (found.kind, found.complete, found.bytes, found.others) == ("files", True, 15, 2)
    assert found.table is None
    (folder / "y=1" / "_delta_log").mkdir()
    assert (await places.look("/lake/y=1", deep=True)).table == "delta"


@pytest.mark.parametrize(("limit", "shown", "complete"), [(3, 3, True), (2, 2, False)])
async def test_the_number_of_files_has_a_limit(folder, monkeypatch, limit, shown, complete):
    _make(folder, "a/deep/1.parquet", "b/2.parquet", "z.parquet")
    monkeypatch.setattr(under, "FILES_SHOWN", limit)
    found = await places.look("/lake", deep=True)
    assert (len(found.entries), found.complete) == (shown, complete)
    assert found.bytes == 5 * shown
    # Those that are less deep are found first.
    assert ("a/deep/1.parquet" in [each.name for each in found.entries]) is complete


async def test_looking_for_files_ends_in_time(folder, monkeypatch):
    _make(folder, "1.parquet", "a/2.parquet")
    times = iter([0.0, under.SECONDS + 1])
    monkeypatch.setattr(under, "time", SimpleNamespace(monotonic=lambda: next(times)))
    found = await places.look("/lake", deep=True)
    assert ([each.name for each in found.entries], found.complete) == (["1.parquet"], False)


async def test_links_do_not_lead_out_of_the_folder_or_in_circles(folder, tmp_path):
    _make(folder, "in/a.parquet")
    _make(tmp_path, "secret/b.parquet")
    try:
        (folder / "in" / "circle").symlink_to(folder, target_is_directory=True)
        (folder / "out").symlink_to(tmp_path / "secret", target_is_directory=True)
    except OSError:
        pytest.skip("Windows needs extra rights to create links")
    found = await places.look("/lake", deep=True)
    assert [each.name for each in found.entries] == ["in/a.parquet"]


@pytest.mark.parametrize(("inside", "table"), [("_delta_log", "delta"), ("metadata", "iceberg")])
async def test_the_folder_of_a_table_is_recognized(folder, inside, table):
    (folder / "t" / inside).mkdir(parents=True)
    assert (await places.look("/lake/t")).table == table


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
            await places.look(path)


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
    found = await places.look("s3://lake/in")
    assert [each.path for each in found.entries] == [f"s3://lake/in/{name}" for name in names]
    for each in found.entries:
        assert (await places.look(each.path)).rows == 1
    assert (await places.look("s3a://lake")).folders == 1
    with pytest.raises(NotFoundError):
        await places.look("s3://lake/other")


@pytest.fixture(params=["sweep", "walk"])
def way(request, monkeypatch):
    """Both ways to search on S3. The second is for a sign-in through a role."""
    if request.param == "walk":
        monkeypatch.setattr(iceberg_io.ReadOnlyFileIO, "s3_client", lambda self, bucket: None)
    return request.param


async def test_files_on_s3_are_found_in_every_folder_below(s3, way):
    names = ["y=1/a b%20c.parquet", "y=2/m=1/q?x#y.parquet", "top.parquet"]
    for name in [*names, "_tmp/x.parquet", "y=1/_SUCCESS", "y=1/000000_0", "y=3/", "metadata/v1"]:
        s3.put_object(Bucket="lake", Key=f"{way}/{name}", Body=b"12345")
    found = await places.look(f"s3a://lake/{way}/", deep=True)
    assert [(each.name, each.path, each.bytes) for each in found.entries] == [
        (name, f"s3a://lake/{way}/{name}", 5) for name in sorted(names)
    ]
    assert (found.complete, found.others, found.table) == (True, 2, "iceberg")
    assert all(each.changed_at for each in found.entries)
    # A whole bucket, which the other tests also use.
    everything = await places.look("s3://lake", deep=True)
    assert f"{way}/top.parquet" in [each.name for each in everything.entries]
    assert everything.table is None


async def test_a_sweep_of_s3_stops_at_the_limit(s3, monkeypatch):
    for number in range(5):
        s3.put_object(Bucket="lake", Key=f"many/{number}.parquet", Body=b"12345")
    given = iceberg_io.ReadOnlyFileIO.s3_client
    asked = []

    def in_small_pages(self, bucket):
        client = given(self, bucket)

        def small(params, **_):
            if params.get("MaxKeys") != 1:
                params["MaxKeys"] = 2
                asked.append(params)

        client.meta.events.register("provide-client-params.s3.ListObjectsV2", small)
        return client

    monkeypatch.setattr(iceberg_io.ReadOnlyFileIO, "s3_client", in_small_pages)
    found = await places.look("s3://lake/many", deep=True)
    assert (len(found.entries), found.complete, len(asked)) == (5, True, 3)

    asked.clear()
    monkeypatch.setattr(under, "FILES_SHOWN", 1)
    found = await places.look("s3://lake/many", deep=True)
    assert ([each.name for each in found.entries], found.complete) == (["0.parquet"], False)
    assert len(asked) == 1


def test_the_client_for_s3_signs_in_as_the_catalog_says():
    own = {"s3.access-key-id": "own", "s3.secret-access-key": "key", "s3.region": "eu-west-1"}
    client = iceberg_io.ReadOnlyFileIO(own).s3_client("lake")
    assert client.meta.region_name == "eu-west-1"
    assert client._request_signer._credentials.access_key == "own"
    client = iceberg_io.ReadOnlyFileIO({"s3.anonymous": "true", "s3.region": "x"}).s3_client("lake")
    assert client.meta.config.signature_version is UNSIGNED
    assert iceberg_io.ReadOnlyFileIO({**own, "client.role-arn": "arn"}).s3_client("lake") is None
