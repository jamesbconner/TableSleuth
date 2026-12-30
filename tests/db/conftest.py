"""Fixtures for tests that need PostgreSQL.

They run when ``TEST_DATABASE_URL`` is set, and empty that database's tables, so its name must end
in ``_test``.
"""

import os
from datetime import UTC, datetime

import httpx2
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from tablesleuth.api.dependencies import get_session
from tablesleuth.config import settings
from tablesleuth.db import Base, TrackedTable
from tablesleuth.main import app
from tablesleuth.services import task_updates, tasks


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

    async def publish(task_id):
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
    sent = []
    monkeypatch.setattr(
        tasks.celery_app, "send_task", lambda name, args, task_id: sent.append((name, args))
    )
    return sent


@pytest_asyncio.fixture
async def client(sessions):
    """Call the API against the test database."""

    async def session():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = session
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost") as client:
        yield client
    app.dependency_overrides.clear()
