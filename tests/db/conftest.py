"""Fixtures for tests that need PostgreSQL.

They run when ``TEST_DATABASE_URL`` is set, and empty that database's tables, so its name must end
in ``_test``.
"""

import io
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pyarrow.parquet as pq
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import insert, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from tablesleuth.api.dependencies import get_session
from tablesleuth.config import settings
from tablesleuth.db import Base, FileList, TrackedTable
from tablesleuth.main import app
from tablesleuth.services import inspection, task_updates, tasks
from tablesleuth.services.connections import catalogs
from tablesleuth.services.storage import LocationRules, iceberg_io
from tablesleuth.services.tables import check as check_module
from tablesleuth.services.tables import open as open_module
from tablesleuth.services.unused import find
from tablesleuth.workers import harness
from tablesleuth.workers.inspection import _inspect

TABLES = Path(__file__).resolve().parent.parent / "fixtures" / "tables"


@pytest.fixture(scope="session")
def database_url():
    """Bring the test database up to date with the migrations."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    assert (make_url(url).database or "").endswith("_test"), "Refusing to empty this database"
    original, settings.database_url = settings.database_url, url
    command.upgrade(Config("alembic.ini"), "head")
    yield url
    settings.database_url = original


@pytest_asyncio.fixture
async def sessions(database_url):
    """Open sessions on an empty database."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            await connection.execute(text(f'TRUNCATE "{table.name}" RESTART IDENTITY CASCADE'))
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture(autouse=True)
def published(monkeypatch):
    """Collect the announced task ids instead of sending them to Redis."""
    task_ids = []

    async def publish(task_id, important=False):
        task_ids.append(task_id)

    monkeypatch.setattr(task_updates, "publish", publish)
    return task_ids


@pytest_asyncio.fixture
async def table_ids(sessions):
    """Put two tables in the library, "orders" and "items"."""
    rows = [
        {
            "name": name,
            "source": {"kind": "path", "path": f"s3://lake/{name}"},
            "source_key": name,
            "report": {"result": "readable", "format": "iceberg"},
            "reported_at": datetime.now(UTC),
        }
        for name in ("orders", "items")
    ]
    async with sessions() as session:
        ids = await session.scalars(insert(TrackedTable).returning(TrackedTable.id), rows)
        found = list(ids)
        await session.commit()
    return found


@pytest.fixture(autouse=True)
def queue(monkeypatch):
    """Collect queued tasks instead of sending them to Redis."""
    sent, ids = [], []

    def send(name, args, task_id):
        sent.append((name, args))
        ids.append(task_id)

    async def queued():
        return " ".join(ids)

    monkeypatch.setattr(tasks.celery_app, "send_task", send)
    monkeypatch.setattr(tasks, "queued", queued)
    return sent


@pytest_asyncio.fixture
async def client(sessions, with_key):
    """Call the API against the test database."""

    async def session():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = session
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://localhost", headers=with_key
    ) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def tables(tmp_path, monkeypatch):
    """The test tables, copied to where a test may change them."""
    for name in ("delta", "iceberg"):
        shutil.copytree(TABLES / name, tmp_path / name)
    rules = LocationRules.parse(f"/fixtures={tmp_path}")
    for module in (iceberg_io, open_module, check_module, catalogs, find):
        monkeypatch.setattr(module, "rules", lambda: rules)
    return tmp_path


@pytest.fixture
def inspect(sessions, table_ids):
    """Point the table "orders" at a path, and inspect it as a worker does."""

    async def use(path):
        async with sessions() as session:
            await session.execute(
                update(TrackedTable)
                .where(TrackedTable.id == table_ids[0])
                .values(source={"kind": "path", "path": path})
            )
            await session.commit()
            task_id = (await inspection.start(session, table_ids[0])).id
        await harness._run(task_id, _inspect)
        async with sessions() as session:
            return await tasks.get_task(session, task_id)

    return use


@pytest.fixture
def files(sessions):
    """Return the only stored file list: how many files it says it has, and its rows."""

    async def use():
        async with sessions() as session:
            [found] = await session.scalars(select(FileList))
        return found.files, pq.read_table(io.BytesIO(found.data)).to_pylist()

    return use
