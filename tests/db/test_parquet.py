"""Opens the files that the Files tab lists."""

import pytest
from sqlalchemy import update

from tablesleuth.db import TrackedTable
from tablesleuth.services import inspection
from tablesleuth.services.connections import NotFoundError
from tablesleuth.services.parquet import places
from tablesleuth.services.storage import LocationRules
from tests.db.test_file_lists import list_files, pages

__all__ = ["list_files", "pages"]


@pytest.mark.parametrize(
    "path",
    ["/fixtures/iceberg/v2_evolved", "/fixtures/delta/partitioned", "/fixtures/delta/variant"],
)
async def test_every_listed_file_opens(
    client, tables, table_ids, inspect, pages, monkeypatch, path
):
    rules = LocationRules.parse(f"/fixtures={tables}")
    monkeypatch.setattr(places, "rules", lambda: rules)
    await inspect(path)
    files = (await pages("current", content="data")).json()["files"]
    assert files
    for file in files:
        query = {"path": file["address"], "table": table_ids[0]}
        found = (await client.get("/api/parquet", params=query)).json()
        assert (found["kind"], found["rows"], found["bytes"]) == (
            "file",
            file["rows"],
            file["bytes"],
        )


def test_addresses_of_files():
    def address(path, table_format, kind="PARQUET"):
        file = {"path": path, "format": kind}
        inspection.with_addresses([file], {"format": table_format, "location": "s3://lake/t"})
        return file["address"]

    # Delta encodes the names of files once more, and Iceberg never does.
    assert address("r=a%2520b/x.parquet", "delta") == "s3://lake/t/r=a%20b/x.parquet"
    assert address("s3://other/a%20b.parquet", "delta") == "s3://other/a b.parquet"
    assert address("s3://lake/t/a%20b.parquet", "iceberg") == "s3://lake/t/a%20b.parquet"
    assert address("s3://lake/t/v.puffin", "iceberg", "PUFFIN") is None
    assert address(None, "delta", None) is None


async def test_a_file_is_read_as_its_table_is(client, sessions, table_ids, monkeypatch):
    calls = []

    async def look(*args):
        calls.append(args)
        raise NotFoundError("why")

    monkeypatch.setattr(places, "look", look)
    source = {"kind": "catalog", "catalog": "lake", "namespace": ["a"], "table": "t"}
    async with sessions() as session:
        await session.execute(
            update(TrackedTable).where(TrackedTable.id == table_ids[1]).values(source=source)
        )
        await session.commit()

    for query in ({"table": table_ids[1], "row_group": 2}, {"catalog": "x", "deep": True}):
        response = await client.get("/api/parquet", params={"path": "s3://a", **query})
        assert (response.status_code, response.json()) == (404, {"detail": "why"})
    assert calls[0][:3] == ("s3://a", 2, None)
    assert calls[0][3].model_dump() == source
    assert calls[1] == ("s3://a", None, "x", None, True)

    assert (await client.get("/api/parquet?path=x&table=99")).status_code == 404
    assert (await client.get("/api/parquet?path=")).status_code == 422
    assert len(calls) == 2
