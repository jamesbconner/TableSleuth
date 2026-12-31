"""Signing in and out."""

from fastapi import APIRouter, HTTPException, Request, Response, status

from tablesleuth.api.access import COOKIE, is_encrypted
from tablesleuth.schemas.session import Password, Session
from tablesleuth.services.sign_in import DAYS_SIGNED_IN, SignIn, TooManyWrongPasswordsError

router = APIRouter(prefix="/session", tags=["session"])


def _sign_in(request: Request) -> SignIn:
    found: SignIn = request.app.state.sign_in
    return found


@router.get("")
async def show_session(request: Request) -> Session:
    """Tell whether this browser is signed in."""
    return Session(signed_in=_sign_in(request).is_valid(request.cookies.get(COOKIE, "")))


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
async def sign_in(body: Password, request: Request, response: Response) -> None:
    """Sign in, which is remembered in a cookie."""
    guard = _sign_in(request)
    try:
        right = guard.is_password(body.password.get_secret_value())
    except TooManyWrongPasswordsError:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong passwords. Try again in a minute"
        ) from None
    if not right:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This is not the password")
    response.set_cookie(
        COOKIE,
        guard.new_pass(),
        max_age=DAYS_SIGNED_IN * 86_400,
        secure=is_encrypted(request),
        httponly=True,
        samesite="strict",
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(request: Request, response: Response) -> None:
    """Remove the cookie from this browser."""
    response.delete_cookie(COOKIE, secure=is_encrypted(request), httponly=True, samesite="strict")
