"""Turns the errors of services into HTTP answers."""

from fastapi import HTTPException, status

from tablesleuth.services.connections import ConnectionFailedError, NotFoundError


def http_error(error: ConnectionFailedError | NotFoundError) -> HTTPException:
    """Return the answer for something that is missing, or that can't be reached."""
    missing = isinstance(error, NotFoundError)
    code = status.HTTP_404_NOT_FOUND if missing else status.HTTP_502_BAD_GATEWAY
    return HTTPException(code, str(error))
