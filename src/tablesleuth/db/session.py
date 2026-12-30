"""The API's database engine. Celery tasks need their own, as each runs its own event loop."""

from sqlalchemy.ext.asyncio import create_async_engine

from tablesleuth.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
