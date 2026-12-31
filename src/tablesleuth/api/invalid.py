"""Answers for requests that can't be understood, without repeating what was sent."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError

logger = logging.getLogger(__name__)


async def explain_invalid(_request: Request, error: RequestValidationError) -> JSONResponse:
    """Say what is wrong with a request.

    FastAPI's own answer repeats the value, and fails when that is a number that JSON doesn't have.
    """
    detail = [{name: each[name] for name in ("type", "loc", "msg")} for each in error.errors()]
    return JSONResponse({"detail": detail}, status_code=422)


async def explain_unstorable(_request: Request, error: DataError) -> JSONResponse:
    """Answer a request with a value that PostgreSQL can't take, such as an enormous number."""
    logger.warning("A request has a value that the database can't take: %s", type(error).__name__)
    return JSONResponse(
        {"detail": "A value is too large, or has characters that are not allowed"}, status_code=422
    )


def add_to(app: FastAPI) -> None:
    """Use these answers in an application."""
    app.exception_handler(RequestValidationError)(explain_invalid)
    app.exception_handler(DataError)(explain_unstorable)
