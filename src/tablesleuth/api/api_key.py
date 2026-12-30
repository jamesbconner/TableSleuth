"""Requires a key for the API, when one is configured."""

import secrets
from typing import Final

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from tablesleuth.api.origin import refuse

# Docker's health check has no key.
OPEN_PATHS: Final = {"/api/health"}


class ApiKeyMiddleware:
    """Refuses every request and WebSocket without the right ``X-API-Key`` header.

    It sits in front of all routes, so a new one can't be left open by mistake.
    """

    def __init__(self, app: ASGIApp, key: str) -> None:
        """Wrap an application."""
        self._app = app
        self._key = key.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or refuse it."""
        if scope["type"] in ("http", "websocket") and scope["path"] not in OPEN_PATHS:
            given = Headers(scope=scope).get("x-api-key", "").encode()
            if not secrets.compare_digest(given, self._key):
                await refuse(scope, receive, send, 401, "The API key is missing or wrong")
                return
        await self._app(scope, receive, send)
