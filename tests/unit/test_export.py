"""Tests for the download of the database and settings. Another program stands in for pg_dump."""

import io
import re
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pyiceberg.utils.config import Config

from tablesleuth.config import Settings
from tablesleuth.main import app
from tablesleuth.services.export import CopyFailedError, archive, open_copy
from tablesleuth.services.export.settings_files import catalog_file, environment_file

ROOT = Path(__file__).resolve().parents[2]
SECRETS = ["the-sign-in-password", "the-api-key-of-16", "the-db-password", "AKIASECRET", "t0ken"]
CATALOGS = """
catalog:
  lake:
    type: rest
    uri: https://lake.example/api
    token: t0ken
    s3.access-key-id: AKIASECRET
    s3.region: us-east-2
    header.X-Own: t0ken
  old:
    uri: https://me:t0ken@lake.example
  slash:
    uri: https://me:pa/t0ken@lake.example
    s3.proxy-uri: me:t0ken@proxy:8080
  signed:
    uri: https://lake.example?key=t0ken
"""


@pytest.fixture
def dump(monkeypatch, tmp_path):
    """Decide what the program does that stands in for pg_dump."""
    monkeypatch.setenv("PYICEBERG_HOME", str(tmp_path))
    (tmp_path / ".pyiceberg.yaml").write_text(CATALOGS)
    given = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://me:the-db-password@db:5432/sleuth",
        tablesleuth_password=SECRETS[0],
        tablesleuth_api_key=SECRETS[1],
    )
    monkeypatch.setattr(archive, "settings", given)

    def use(code):
        monkeypatch.setattr(archive, "DUMP", (sys.executable, "-c", code))

    return use


async def _download():
    return b"".join([piece async for piece in await open_copy()])


async def test_the_database_arrives_whole_and_no_secret_does(dump):
    dump(
        "import os, sys; sys.stdout.buffer.write("
        "(os.environ['PGHOST'] + os.environ['PGPORT'] + os.environ['PGUSER']"
        " + os.environ['PGDATABASE']).encode() + bytes(range(256)) * 5000)"
    )
    content = await _download()
    with zipfile.ZipFile(io.BytesIO(content)) as file:
        assert file.testzip() is None
        found = {name: file.read(name) for name in file.namelist()}
    database = found.pop("database.dump")
    assert database == b"db5432mesleuth" + bytes(range(256)) * 5000
    assert set(found) == {"README.txt", "settings.env", "pyiceberg.yaml"}
    everything = b"".join(found.values()).decode()
    assert not [secret for secret in SECRETS if secret in everything]
    for name in ("TABLESLEUTH_API_KEY", "token of the catalog lake", "uri of the catalog old"):
        assert name in found["README.txt"].decode()


async def test_the_password_of_the_database_is_passed_on(dump):
    dump("import os; print(os.environ['PGPASSWORD'])")
    with zipfile.ZipFile(io.BytesIO(await _download())) as file:
        assert file.read("database.dump").strip() == b"the-db-password"


async def test_an_encrypted_connection_stays_encrypted(dump, monkeypatch):
    dump("import os; print(os.environ['PGSSLMODE'])")
    address = "postgresql+asyncpg://me:x@db/sleuth"
    monkeypatch.setattr(archive.settings, "database_url", f"{address}?ssl=verify-full")
    with zipfile.ZipFile(io.BytesIO(await _download())) as file:
        assert file.read("database.dump").strip() == b"verify-full"
    monkeypatch.setattr(archive.settings, "database_url", f"{address}?direct_tls=true")
    with pytest.raises(CopyFailedError, match="direct_tls"):
        await open_copy()


async def test_a_copy_that_breaks_off_is_no_file(dump):
    dump("import sys; sys.stdout.buffer.write(b'x' * 1_000_000); sys.stdout.flush(); sys.exit(1)")
    received = bytearray()
    with pytest.raises(CopyFailedError, match="broke off"):
        async for piece in await open_copy():
            received += piece
    assert received
    assert not zipfile.is_zipfile(io.BytesIO(received))


async def test_the_program_ends_when_nobody_wants_the_rest(dump, monkeypatch):
    dump("import sys\nwhile True: sys.stdout.buffer.write(b'x' * 100_000)")
    started = []
    start = archive.asyncio.create_subprocess_exec

    async def watched(*args, **kwargs):
        started.append(await start(*args, **kwargs))
        return started[-1]

    monkeypatch.setattr(archive.asyncio, "create_subprocess_exec", watched)
    copy = await open_copy()
    await anext(copy)
    assert started[0].returncode is None
    await copy.aclose()
    assert started[0].returncode is not None


def test_what_goes_wrong_at_the_start_is_an_answer(dump, with_key, monkeypatch):
    with TestClient(app, base_url="http://localhost", headers=with_key) as client:
        dump("raise SystemExit(1)")
        failed = client.get("/api/backup")
        assert (failed.status_code, "could not be copied" in failed.json()["detail"]) == (503, True)
        monkeypatch.setattr(archive, "DUMP", ("there-is-no-such-program",))
        assert "pg_dump is missing" in client.get("/api/backup").json()["detail"]
        dump("print('data')")
        good = client.get("/api/backup")
        name = r'attachment; filename="tablesleuth-[\d-]+\.zip"'
        assert re.fullmatch(name, good.headers["content-disposition"])
        assert zipfile.is_zipfile(io.BytesIO(good.content))
        assert client.get("/api/backup", headers={"x-api-key": "wrong"}).status_code == 401


async def test_a_catalog_file_with_a_mistake_is_left_out(dump, tmp_path):
    dump("print('data')")
    (tmp_path / ".pyiceberg.yaml").write_text("catalog:\n  lake: [t0ken\n")
    with zipfile.ZipFile(io.BytesIO(await _download())) as file:
        assert "pyiceberg.yaml" not in file.namelist()
        assert "the whole catalog file" in file.read("README.txt").decode()


def test_pyiceberg_reads_the_catalog_file(tmp_path, monkeypatch):
    given = {
        "my: lake": {"type": "glue", "warehouse": "C:\\lake # 1", "glue.skip-archive": "true"},
        "née": {"uri": 'sqlite:////tables/"c".db', "password": "x"},
        "secret": {"token": "x"},
    }
    text, left_out = catalog_file(given)
    assert left_out == ["password of the catalog née", "token of the catalog secret"]
    (tmp_path / ".pyiceberg.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setenv("PYICEBERG_HOME", str(tmp_path))
    config = Config()
    assert sorted(config.get_known_catalogs()) == ["my: lake", "née"]
    assert config.get_catalog_config("my: lake") == given["my: lake"]
    assert config.get_catalog_config("née") == {"uri": given["née"]["uri"]}


def test_the_settings_have_their_names_from_the_example(monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "it's mine")
    monkeypatch.delenv("AWS_REGION", raising=False)
    folders = "D:/lake=/tables;E:/old=/tables;warehouse=/tables"
    text, left_out = environment_file(Settings(_env_file=None, local_folders=folders))
    lines = text.splitlines()
    assert "LOCAL_TABLES_DIR=D:/lake" in lines
    assert "PATH_MAPPING=E:/old=/tables;warehouse=/tables" in lines
    assert "AWS_PROFILE='it\\'s mine'" in lines
    assert not any(line.startswith("AWS_REGION") for line in lines)
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = {line.partition("=")[0] for line in lines} | set(left_out)
    assert names <= set(re.findall(r"^(?:# )?([A-Z_]+)=", example, re.MULTILINE))


def test_pg_dump_is_as_old_as_the_database():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    [database] = re.findall(r"image: postgres:(\d+)", compose)
    image = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert set(re.findall(r"postgres(?:ql)?[:/](\d+)", image)) == {database}
