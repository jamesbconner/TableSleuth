"""Decides who may use the API: whoever signed in with the password, or has the API key.

It sits in front of all routes, so a new one can't be left open by mistake.
"""

import secrets
from typing import Final

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from tablesleuth.api.origin import refuse
from tablesleuth.services.sign_in import SignIn

COOKIE: Final = "tablesleuth_session"
# Docker, AWS and Azure ask for the health from inside, without HTTPS and without signing in.
HEALTH: Final = "/api/health"
OPEN_PATHS: Final = {HEALTH, "/api/session"}
_THIS_COMPUTER: Final = {"localhost", "127.0.0.1", "::1"}


def is_encrypted(connection: HTTPConnection) -> bool:
    """Tell whether the browser used HTTPS.

    That ends at the load balancer, which says so in a header. Someone could forge it, but only for
    a connection of their own.
    """
    first = connection.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    return (first or connection.url.scheme) in ("https", "wss")


def _is_private(connection: HTTPConnection) -> bool:
    """Tell whether nobody on the way can read along."""
    return connection.url.hostname in _THIS_COMPUTER or is_encrypted(connection)


class AccessMiddleware:
    """Refuses requests and WebSockets of people who are not signed in, or that others can read."""

    def __init__(self, app: ASGIApp, sign_in: SignIn, key: str) -> None:
        """Wrap an application. Without a key, programs can't use it."""
        self._app = app
        self._sign_in = sign_in
        self._key = key.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or refuse it."""
        if scope["type"] in ("http", "websocket") and scope["path"] != HEALTH:
            connection = HTTPConnection(scope)
            if not _is_private(connection):
                await refuse(scope, receive, send, 403, "TableSleuth can only be used over HTTPS")
                return
            if scope["path"] not in OPEN_PATHS and not self._is_known(connection):
                wrong_key = connection.headers.get("x-api-key")
                detail = "The API key is wrong" if wrong_key else "Sign in first"
                await refuse(scope, receive, send, 401, detail)
                return
        await self._app(scope, receive, send)

    def _is_known(self, connection: HTTPConnection) -> bool:
        given = connection.headers.get("x-api-key", "").encode()
        if self._key and secrets.compare_digest(given, self._key):
            return True
        return self._sign_in.is_valid(connection.cookies.get(COOKIE, ""))
