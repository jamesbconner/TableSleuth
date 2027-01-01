"""Tests for finding the tables in a folder, locally and on S3."""

from types import SimpleNamespace

import boto3
import pytest
from moto.server import ThreadedMotoServer

from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.storage import LocationRules, aws, folders, iceberg_io
from tablesleuth.services.tables import find_tables, under

DELTA = "_delta_log/00000000000000000000.json"
ICEBERG = "metadata/00000-1b2c.metadata.json"
# Two tables in the first folders, one further down, and things that only look like tables.
FILES = [
    f"sales/orders/{DELTA}",
    "sales/orders/day=1/a.parquet",
    # Inside of a table, so it is not one itself.
    f"sales/orders/backup/{DELTA}",
    f"sales/items/{ICEBERG}",
    "sales/items/data/a.parquet",
    "sales/2026/old/metadata/v3.gz.metadata.json",
    "photos/metadata/list.txt",
    f"photos/metadata/inner/{DELTA}",
    f"_tmp/half/{DELTA}",
    "readme.txt",
]
FOUND = [
    ("photos/metadata/inner", "delta"),
    ("sales/2026/old", "iceberg"),
    ("sales/items", "iceberg"),
    ("sales/orders", "delta"),
]


@pytest.fixture
def lake(tmp_path, monkeypatch):
    """An allowed folder, which is called /lake."""
    lake = tmp_path / "lake"
    for name in FILES:
        (lake / name).parent.mkdir(parents=True, exist_ok=True)
        (lake / name).touch()
    rules = LocationRules.parse(f"/lake={lake}")
    for module in (under, folders, iceberg_io):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return lake


def _named(found):
    return [(each.name, each.format) for each in found.tables]


async def test_tables_are_found_in_every_folder_below(lake):
    found = await find_tables("/lake/")
    assert (_named(found), found.complete) == (FOUND, True)
    assert found.tables[-1].place == (lake / "sales/orders").resolve().as_posix()
    # A table's own folder has one table, which has no path from there.
    assert _named(await find_tables("/lake/sales/orders")) == [("", "delta")]


async def test_what_is_not_a_folder_to_search(lake):
    for path, error, message in (
        ("/lake/none", NotFoundError, "no folder"),
        ("/lake/readme.txt", NotFoundError, "no folder"),
        ("/lake/../other", ConnectionFailedError, "outside the folders"),
    ):
        with pytest.raises(error, match=message):
            await find_tables(path)


@pytest.mark.parametrize(("limit", "complete"), [(4, True), (3, False)])
async def test_the_number_of_tables_has_a_limit(lake, monkeypatch, limit, complete):
    monkeypatch.setattr(under, "TABLES_SHOWN", limit)
    found = await find_tables("/lake")
    assert (len(found.tables), found.complete) == (limit, complete)


async def test_the_search_ends_in_time(lake, monkeypatch):
    times = iter([0.0, 0.0, under.SECONDS + 1])
    monkeypatch.setattr(under, "time", SimpleNamespace(monotonic=lambda: next(times)))
    found = await find_tables("/lake/sales")
    assert (_named(found), found.complete) == ([], False)


async def test_links_do_not_lead_out_of_the_folder_or_in_circles(lake, tmp_path):
    (tmp_path / "secret/t/_delta_log").mkdir(parents=True)
    try:
        (lake / "sales/circle").symlink_to(lake, target_is_directory=True)
        (lake / "out").symlink_to(tmp_path / "secret", target_is_directory=True)
    except OSError:
        pytest.skip("Windows needs extra rights to create links")
    assert _named(await find_tables("/lake")) == FOUND


@pytest.fixture
def s3(monkeypatch):
    """An S3 with the same files in a bucket that no other test uses. Moto keeps them."""
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    endpoint = "http://{}:{}".format(*server.get_host_and_port())
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    found = {"s3.endpoint": endpoint, "s3.region": "us-east-1"}
    monkeypatch.setattr(iceberg_io, "s3_defaults", lambda given: aws.s3_defaults(given) | found)
    client = boto3.client("s3", region_name="us-east-1", endpoint_url=endpoint)
    client.create_bucket(Bucket="below")
    for name in FILES:
        client.put_object(Bucket="below", Key=name, Body=b"")
    yield client
    server.stop()


async def test_tables_on_s3(s3, monkeypatch):
    found = await find_tables("s3a://below")
    assert (_named(found), found.complete) == (FOUND, True)
    assert found.tables[-1].place == "s3://below/sales/orders"
    assert _named(await find_tables("s3://below/sales/")) == [
        ("2026/old", "iceberg"),
        ("items", "iceberg"),
        ("orders", "delta"),
    ]
    with pytest.raises(NotFoundError, match="no folder"):
        await find_tables("s3://below/none")


async def test_a_folder_on_s3_is_read_page_by_page(s3):
    """The sign of a table can be on any page, and a large folder must not hold up the end."""
    for number in range(5):
        s3.put_object(Bucket="below", Key=f"many/{number}.parquet", Body=b"")
    s3.put_object(Bucket="below", Key=f"many/{DELTA}", Body=b"")
    paginate = s3.get_paginator("list_objects_v2").paginate
    asked = []

    def small_pages(**which):
        for page in paginate(**which, PaginationConfig={"PageSize": 2}):
            asked.append(which["Prefix"])
            yield page

    client = SimpleNamespace(get_paginator=lambda _: SimpleNamespace(paginate=small_pages))
    found = under._look("below/many", under._names_on_s3(client, lambda: False))
    assert (found.format, asked) == ("delta", ["many/"] * 3)
    asked.clear()
    found = under._look("below/many", under._names_on_s3(client, lambda: True))
    assert (found.format, asked) == (None, ["many/"])
