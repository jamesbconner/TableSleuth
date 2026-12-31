"""Checks what is said about version 3 of the Iceberg format against tables that Spark wrote."""

import pytest

from tests.db.test_inspections import EXPECTED, _edit, _newest


@pytest.fixture
def look(client, table_ids, inspect):
    """Inspect a test table, and ask what version 3 means for it."""

    async def use(path):
        await inspect(path)
        response = await client.get(f"/api/tables/{table_ids[0]}/version-3")
        assert response.status_code == 200
        return response.json()

    return use


def _engine(found, name):
    return next(each for each in found["engines"] if each["name"] == name)


async def test_a_table_with_position_deletes(tables, look):
    found = await look(_newest(tables, "iceberg/v2_position_deletes"))
    assert (found["format_version"], found["position_deletes"], found["equality_deletes"]) == (
        2,
        45,
        0,
    )
    [writer] = found["writers"]
    assert (writer["name"], writer["library"]) == ("spark 4.1.4", "1.12.0")
    assert writer["versions"] == len(EXPECTED["iceberg/v2_position_deletes"]["snapshots"])
    wrote = {each["name"] for each in found["engines"] if each["may_have_written"]}
    assert wrote == {"Spark on AWS Glue", "Spark on Amazon EMR", "Databricks"}
    assert all(each["here"] == [] for each in found["engines"])


async def test_equality_deletes_stand_in_the_way_of_one_engine(tables, look):
    found = await look(_newest(tables, "iceberg/v2_equality_deletes"))
    assert found["equality_deletes"] == 5
    assert ["equality deletes" in "".join(each["here"]) for each in found["engines"]] == [
        each["name"] == "Amazon Redshift" for each in found["engines"]
    ]


async def test_columns_that_an_engine_does_not_support(tables, look):
    # It has the columns id, address (a struct) and tags (a list).
    found = await look(_newest(tables, "iceberg/v2_branches"))
    assert _engine(found, "Amazon Redshift")["here"] == [
        "It doesn't support the types of these columns: address, tags"
    ]
    assert _engine(found, "Snowflake")["here"] == []


async def test_a_table_that_was_upgraded(tables, look):
    """The first write numbers every row, and merges deletes only where it deletes more."""
    name = "iceberg/v3_upgraded"
    found = await look(_newest(tables, name))
    assert found["format_version"] == 3
    spark = EXPECTED[name]
    assert spark["numbered_rows"] == spark["rows"]
    assert spark["delete_files"] == ["PARQUET", "PUFFIN"]


async def test_writers_that_leave_another_trace(tables, look):
    path = _newest(tables, "iceberg/v1_copy_on_write")

    def rewrite(metadata):
        first, second, _ = metadata["snapshots"]
        first["summary"] = {"operation": "append"}
        second["summary"] = {"operation": "append", "trino_query_id": "20261231_1"}

    _edit(tables / path.removeprefix("/fixtures/"), rewrite)
    found = await look(path)
    assert [each["name"] for each in found["writers"]] == ["spark 4.1.4", "Trino or Athena", None]
    assert _engine(found, "Amazon Athena")["may_have_written"]
    assert _engine(found, "Trino")["may_have_written"]
    assert not _engine(found, "Snowflake")["may_have_written"]


async def test_deletes_that_are_not_recorded_stay_unknown(tables, look):
    path = _newest(tables, "iceberg/v1_copy_on_write")

    def forget(metadata):
        metadata["snapshots"][-1]["summary"] = {"operation": "append"}

    _edit(tables / path.removeprefix("/fixtures/"), forget)
    found = await look(path)
    assert (found["position_deletes"], found["equality_deletes"]) == (None, None)


async def test_a_table_without_versions(tables, look):
    path = _newest(tables, "iceberg/v1_copy_on_write")

    def empty(metadata):
        metadata |= {"snapshots": [], "snapshot-log": [], "refs": {}, "current-snapshot-id": -1}

    _edit(tables / path.removeprefix("/fixtures/"), empty)
    found = await look(path)
    assert (found["position_deletes"], found["equality_deletes"]) == (0, 0)
    assert found["writers"] == []
    # A path has no name in Spark.
    assert found["command"] is None


async def test_other_tables(client, tables, table_ids, inspect):
    address = f"/api/tables/{table_ids[0]}/version-3"
    # Nothing was inspected yet.
    assert (await client.get(address)).json() is None
    await inspect("/fixtures/delta/clustering")
    assert (await client.get(address)).status_code == 404
    assert (await client.get("/api/tables/999999/version-3")).status_code == 404
