"""The TableSleuth API."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from tablesleuth import __version__
from tablesleuth.api import docs, invalid, websocket
from tablesleuth.api.access import AccessMiddleware
from tablesleuth.api.origin import SameOriginMiddleware
from tablesleuth.api.routes import (
    connections,
    console,
    export,
    findings,
    health,
    limits,
    parquet,
    profiles,
    row_changes,
    samples,
    session,
    skipping,
    speed,
    tables,
    tasks,
    unused,
    version3,
)
from tablesleuth.config import settings
from tablesleuth.db.session import engine, session_factory
from tablesleuth.services.cleanup import keep_clean
from tablesleuth.services.lost_tasks import LostTaskWatch
from tablesleuth.services.sign_in import SignIn


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Look after tasks while the API runs, and close the database connections after it."""
    # Stops here when there is no password.
    app.state.sign_in.prepare()
    running = [
        asyncio.create_task(LostTaskWatch(session_factory).run()),
        asyncio.create_task(keep_clean(session_factory)),
    ]
    yield
    for each in running:
        each.cancel()
    await asyncio.gather(*running, return_exceptions=True)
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
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.sign_in = SignIn(settings.tablesleuth_password.get_secret_value())
    app.add_middleware(
        AccessMiddleware,
        sign_in=app.state.sign_in,
        key=settings.tablesleuth_api_key.get_secret_value(),
    )
    app.add_middleware(SameOriginMiddleware)
    # Added last, so it runs first: the origin check relies on the host name being trusted.
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[host.strip() for host in settings.allowed_hosts.split(",")],
        www_redirect=False,
    )
    invalid.add_to(app)
    app.include_router(docs.router, prefix="/api")
    app.include_router(console.router, prefix="/api")
    app.include_router(export.router, prefix="/api")
    app.include_router(findings.router, prefix="/api")
    app.include_router(limits.router, prefix="/api")
    app.include_router(health.router, prefix="/api")
    app.include_router(connections.router, prefix="/api")
    app.include_router(parquet.router, prefix="/api")
    app.include_router(profiles.router, prefix="/api")
    app.include_router(skipping.router, prefix="/api")
    app.include_router(speed.router, prefix="/api")
    app.include_router(samples.router, prefix="/api")
    app.include_router(row_changes.router, prefix="/api")
    app.include_router(session.router, prefix="/api")
    app.include_router(tables.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(unused.router, prefix="/api")
    app.include_router(version3.router, prefix="/api")
    app.include_router(websocket.router, prefix="/api")
    return app


app = create_app()
