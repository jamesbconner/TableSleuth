"""Stops other websites from using the API through the browser of someone who runs TableSleuth."""

from typing import Final
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketClose

SAFE_METHODS: Final = {"GET", "HEAD", "OPTIONS"}


async def refuse(scope: Scope, receive: Receive, send: Send, status: int, detail: str) -> None:
    """Answer a request with an error, or close a WebSocket before it opens."""
    if scope["type"] == "websocket":
        await WebSocketClose(code=1008)(scope, receive, send)
    else:
        await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)


class SameOriginMiddleware:
    """Refuses changes and WebSockets that a browser sends on behalf of another website.

    Browsers always say which site such a request comes from. Requests without an ``Origin``
    don't come from a web page, and are let through.

    Only safe behind ``TrustedHostMiddleware``. Without it, a website that points its own name at
    this computer would match its own origin.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap an application."""
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or refuse it."""
        checked = scope["type"] == "websocket" or (
            scope["type"] == "http" and scope["method"] not in SAFE_METHODS
        )
        if checked:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin is not None and urlsplit(origin).netloc != headers.get("host"):
                await refuse(
                    scope, receive, send, 403, "Requests from other websites are not allowed"
                )
                return
        await self._app(scope, receive, send)
