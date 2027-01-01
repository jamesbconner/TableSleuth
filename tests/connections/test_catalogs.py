"""Tests for listing catalogs. Glue is moto, and the REST server runs inside the test."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import boto3
import pytest
from moto import mock_aws
from pyiceberg.catalog.sql import SqlCatalog

from tablesleuth.schemas.tables import CatalogSource
from tablesleuth.services import connections
from tablesleuth.services.connections import (
    ConnectionFailedError,
    NotFoundError,
    catalogs,
    errors,
    run,
)
from tablesleuth.services.storage import LocationRules, ReadOnlyFileIO, aws

ICEBERG = Path(__file__).resolve().parent.parent / "fixtures/tables/iceberg/v2_position_deletes"
GLUE = "catalog:\n  lake:\n    type: glue\n"


async def test_catalogs_are_listed_with_their_kind(catalog_file):
    catalog_file(GLUE)
    assert [each.name for each in await connections.list_catalogs()] == ["lake"]

    # Noticed without a restart.
    catalog_file("""
catalog:
  lake:
    type: glue
  buckets:
    type: rest
    uri: https://example.com
    rest.signing-name: s3tables
  server:
    uri: http://example.com
  file:
    type: sql
    uri: sqlite:///x.db
  postgres:
    type: sql
    uri: postgresql://x
  custom:
    py-catalog-impl: os.system
""")
    assert {each.name: each.kind for each in await connections.list_catalogs()} == {
        "lake": "glue",
        "buckets": "s3tables",
        "server": "rest",
        "file": "sqlite",
        "postgres": "unsupported",
        "custom": "unsupported",
    }
    for name in ("postgres", "custom"):
        with pytest.raises(ConnectionFailedError, match="are supported"):
            await connections.list_namespaces(name)
    with pytest.raises(NotFoundError):
        await connections.list_namespaces("other")


async def test_a_broken_file_keeps_its_secrets(catalog_file, caplog):
    catalog_file("catalog:\n  lake:\n    glue.secret-access-key: hunter2\n   type: glue\n")
    with pytest.raises(ConnectionFailedError, match="has a mistake near line") as error:
        await connections.list_catalogs()
    assert "hunter2" not in str(error.value) + caplog.text


async def test_without_a_file_there_are_no_catalogs(monkeypatch):
    monkeypatch.setattr(catalogs.Config, "_from_configuration_files", staticmethod(lambda: None))
    assert await connections.list_catalogs() == []


async def test_glue_lists_iceberg_and_delta_tables(catalog_file, aws_keys):
    catalog_file(GLUE)
    with mock_aws():
        glue = boto3.client("glue", region_name="us-east-1")
        for database in ("sales", "empty"):
            glue.create_database(DatabaseInput={"Name": database})
        provider = "spark.sql.sources.provider"
        for table, parameters in {
            "orders": {"table_type": "ICEBERG"},
            "old": {"table_type": "HIVE"},
            "items": {"table_type": "iceberg"},
            "from_athena": {"table_type": "DELTA"},
            "from_spark": {provider: "delta"},
            "for_both": {"table_type": "ICEBERG", provider: "delta"},
            "files": {provider: "parquet"},
        }.items():
            glue.create_table(
                DatabaseName="sales", TableInput={"Name": table, "Parameters": parameters}
            )
        assert await connections.list_namespaces("lake") == [["empty"], ["sales"]]
        found = await connections.list_tables("lake", ["sales"])
        assert [(each.name, each.format) for each in found] == [
            ("for_both", "iceberg"),
            ("from_athena", "delta"),
            ("from_spark", "delta"),
            ("items", "iceberg"),
            ("orders", "iceberg"),
        ]
        assert await connections.list_tables("lake", ["empty"]) == []
        for namespace in (["missing"], ["sales", "inner"]):
            with pytest.raises(NotFoundError):
                await connections.list_tables("lake", namespace)


async def test_glue_lists_folders_of_parquet_files(catalog_file, aws_keys):
    catalog_file(GLUE + "  buckets:\n    type: sql\n    uri: sqlite:///none.db\n")
    hive = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    tables = {
        "plain": ({}, hive),
        "classified": ({"classification": "parquet"}, ""),
        "from_spark": ({"spark.sql.sources.provider": "PARQUET"}, hive),
        "iceberg": ({"table_type": "ICEBERG"}, hive),
        "delta": ({"spark.sql.sources.provider": "delta"}, hive),
        "hudi": ({}, "org.apache.hudi.hadoop.HoodieParquetInputFormat"),
        "csv": ({"classification": "csv"}, "org.apache.hadoop.mapred.TextInputFormat"),
    }
    with mock_aws():
        glue = boto3.client("glue", region_name="us-east-1")
        glue.create_database(DatabaseInput={"Name": "sales"})
        for name, (parameters, reader) in tables.items():
            table = {
                "Name": name,
                "Parameters": parameters,
                "StorageDescriptor": {"Location": f"s3://lake/{name}/", "InputFormat": reader},
                "PartitionKeys": [{"Name": "day", "Type": "date"}] if name == "plain" else [],
            }
            glue.create_table(DatabaseName="sales", TableInput=table)
        glue.create_table(DatabaseName="sales", TableInput={"Name": "view"})
        found = await connections.list_hive_tables("lake", ["sales"])
        with pytest.raises(NotFoundError):
            await connections.list_hive_tables("lake", ["missing"])
    assert [(each.name, each.location, each.partitioned_by) for each in found] == [
        ("classified", "s3://lake/classified/", []),
        ("from_spark", "s3://lake/from_spark/", []),
        ("plain", "s3://lake/plain/", ["day"]),
    ]


async def test_glue_does_not_wait_for_minutes(catalog_file, aws_keys):
    catalog_file(GLUE)
    with catalogs.open_catalog("lake") as catalog:
        config = catalog.glue.meta.config
    assert (config.connect_timeout, config.read_timeout) == (aws.CONNECT_SECONDS, aws.READ_SECONDS)
    assert config.retries["total_max_attempts"] == 2


async def test_glue_says_what_is_missing(catalog_file, aws_keys, monkeypatch):
    catalog_file(GLUE)
    monkeypatch.delenv("AWS_REGION")
    with pytest.raises(ConnectionFailedError, match="No AWS region"):
        await connections.list_namespaces("lake")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")
    with pytest.raises(ConnectionFailedError, match="No AWS credentials"):
        await connections.list_namespaces("lake")


@pytest.fixture
def sqlite(tmp_path, monkeypatch, catalog_file):
    """A SQLite catalog in the allowed folder, recorded under the path it had on another PC."""
    folder = tmp_path / "my tables"
    folder.mkdir()
    file = folder / "catalog 100%.db"
    catalog = SqlCatalog("local", uri=f"sqlite:///{file.as_posix()}")
    catalog.create_namespace("dev")
    catalog.close()
    rules = LocationRules.parse(f"D:/lake={folder}")
    monkeypatch.setattr(catalogs, "rules", lambda: rules)

    def use(path: str) -> None:
        catalog_file(f"catalog:\n  local:\n    type: sql\n    uri: sqlite:///{path}\n")

    use("D:/lake/catalog 100%.db")
    return file, use


async def test_a_sqlite_catalog_is_read_and_not_changed(sqlite):
    file, _ = sqlite
    before = file.read_bytes()
    assert await connections.list_namespaces("local") == [["dev"]]
    assert await connections.list_tables("local", ["dev"]) == []
    with catalogs.open_catalog("local") as catalog, pytest.raises(Exception, match="readonly"):
        catalog.create_namespace("new")
    assert file.read_bytes() == before
    assert [each.name for each in file.parent.iterdir()] == [file.name]


async def test_only_glue_has_hive_tables(sqlite):
    assert await connections.list_hive_tables("local", ["dev"]) == []


async def test_files_are_read_with_the_settings_of_their_catalog(catalog_file, server):
    assert catalogs.open_reader(None).properties == {}
    with pytest.raises(NotFoundError):
        catalogs.open_reader("other")

    source = CatalogSource(kind="catalog", catalog="server", namespace=["a"], table="t")
    server["/v1/namespaces/a/tables/t"] = _refusal(404, "no")
    with pytest.raises(NotFoundError, match="no longer has this table"):
        catalogs.open_reader(None, source)
    metadata = json.loads((ICEBERG / "metadata/v1.metadata.json").read_text(encoding="utf-8"))
    server["/v1/namespaces/a/tables/t"] = (
        200,
        {"metadata": metadata, "config": {"s3.access-key-id": "for-this-table"}},
    )
    assert catalogs.open_reader(None, source).properties["s3.access-key-id"] == "for-this-table"

    catalog_file(GLUE + "    s3.region: eu-west-1\n")
    assert catalogs.open_reader("lake").properties["s3.region"] == "eu-west-1"


async def test_other_files_are_refused(sqlite, tmp_path):
    file, use = sqlite
    use((tmp_path / "other.db").as_posix())
    with pytest.raises(ConnectionFailedError, match="outside the folders"):
        await connections.list_namespaces("local")
    use("D:/lake/missing.db")
    with pytest.raises(ConnectionFailedError, match="doesn't exist"):
        await connections.list_namespaces("local")
    empty = file.parent / "empty.db"
    empty.touch()
    use("D:/lake/empty.db")
    with pytest.raises(ConnectionFailedError, match="as an Iceberg catalog"):
        await connections.list_namespaces("local")
    assert empty.read_bytes() == b""


@pytest.fixture
def server(catalog_file):
    """A REST catalog. Tests change what it answers, by path."""
    answers = {
        "/v1/config": (200, {"defaults": {}, "overrides": {"py-io-impl": "other.Reader"}}),
        "/v1/namespaces": (200, {"namespaces": [["b"], ["a"]]}),
    }
    stop = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            answer = answers.get(self.path.split("?")[0])
            if answer is None:
                stop.wait(10)
                return
            body = json.dumps(answer[1]).encode()
            self.send_response(answer[0])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http.daemon_threads = True
    threading.Thread(target=http.serve_forever, daemon=True).start()
    uri = f"http://127.0.0.1:{http.server_port}"
    catalog_file(
        f"catalog:\n  server:\n    type: rest\n    uri: {uri}\n"
        f"  signed:\n    type: rest\n    uri: {uri}\n    rest.sigv4-enabled: 'true'\n"
    )
    yield answers
    stop.set()
    http.shutdown()
    http.server_close()


async def test_a_rest_server_cannot_change_the_connection(server, tmp_path, monkeypatch):
    (tmp_path / "planted.py").write_text("class Auth: pass")
    monkeypatch.syspath_prepend(tmp_path)
    server["/v1/config"][1]["overrides"] = {
        "auth": {"type": "custom", "impl": "planted.Auth"},
        "uri": "http://127.0.0.1:9",
        "ssl": {"cabundle": "/etc/passwd"},
        "prefix": "mine",
    }
    server["/v1/mine/namespaces"] = (200, {"namespaces": [["c"]]})
    assert await connections.list_namespaces("server") == [["c"]]
    assert "planted" not in sys.modules


def _refusal(code, text):
    return code, {"error": {"message": text, "type": "Refused", "code": code}}


async def test_a_rest_catalog_cannot_choose_the_reader(server):
    assert await connections.list_namespaces("server") == [["a"], ["b"]]
    with catalogs.open_catalog("server") as catalog:
        table = {"py-io-impl": "x.Y", "s3.endpoint": "http://x", "s3.access-key-id": "key"}
        reader = catalog._load_file_io(table)
    assert type(reader) is ReadOnlyFileIO
    assert reader.properties["s3.access-key-id"] == "key"
    assert "s3.endpoint" not in reader.properties


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (_refusal(403, "The security token included in the request is expired"), errors.EXPIRED),
        (_refusal(403, "The security token included in the request is invalid"), errors.REFUSED),
        (_refusal(403, "arn:aws:iam::123456789012:user/x may not"), errors.NO_PERMISSION),
        (_refusal(401, "no"), errors.REFUSED),
        (_refusal(503, "later"), errors.NOT_REACHABLE),
        (_refusal(500, "path /secret"), errors.UNKNOWN),
    ],
)
async def test_a_refusal_is_explained(server, answer, message):
    server["/v1/namespaces"] = answer
    with pytest.raises(ConnectionFailedError) as error:
        await connections.list_namespaces("server")
    assert str(error.value) == message


async def test_a_server_that_hangs_is_given_up_on(server, monkeypatch):
    monkeypatch.setattr(catalogs, "READ_SECONDS", 0.2)
    del server["/v1/namespaces"]
    with pytest.raises(ConnectionFailedError, match=errors.NOT_REACHABLE):
        await connections.list_namespaces("server")


async def test_signing_needs_credentials(server, aws_keys, monkeypatch):
    assert await connections.list_namespaces("signed") == [["a"], ["b"]]
    monkeypatch.delenv("AWS_REGION")
    with pytest.raises(ConnectionFailedError, match="No AWS region"):
        await connections.list_namespaces("signed")
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")
    with pytest.raises(ConnectionFailedError, match="No AWS credentials"):
        await connections.list_namespaces("signed")


async def test_nothing_can_fake_a_line_in_the_log(caplog):
    def fail():
        raise ValueError("a\nb\x1b[2J\u2028")

    with pytest.raises(ConnectionFailedError):
        await run.call("x\r\ny", fail)
    assert len(caplog.records) == 1
    assert caplog.records[0].getMessage().isprintable()


async def test_every_call_has_a_limit(monkeypatch):
    monkeypatch.setattr(run, "TOTAL_SECONDS", 0.05)
    done = threading.Event()
    with pytest.raises(ConnectionFailedError, match=errors.NOT_REACHABLE):
        await run.call("test", lambda: done.wait(5))
    done.set()
