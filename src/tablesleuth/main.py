"""The TableSleuth API."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from tablesleuth import __version__
from tablesleuth.api import websocket
from tablesleuth.api.api_key import ApiKeyMiddleware
from tablesleuth.api.origin import SameOriginMiddleware
from tablesleuth.api.routes import connections, health, tables, tasks
from tablesleuth.config import settings
from tablesleuth.db.session import engine


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    """Close the database connections on shutdown."""
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    """Create the FastAPI application.

    Returns:
        The application, with everything it serves under ``/api``.
    """
    app = FastAPI(
        title="TableSleuth",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    if key := settings.tablesleuth_api_key.get_secret_value():
        app.add_middleware(ApiKeyMiddleware, key=key)
    app.add_middleware(SameOriginMiddleware)
    # Added last, so it runs first: the origin check relies on the host name being trusted.
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[host.strip() for host in settings.allowed_hosts.split(",")],
        www_redirect=False,
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(connections.router, prefix="/api")
    app.include_router(tables.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(websocket.router, prefix="/api")
    return app


app = create_app()
