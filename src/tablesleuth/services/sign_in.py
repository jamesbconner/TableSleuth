"""Signing in with the one password of this installation."""

import functools
import hashlib
import hmac
import secrets
import time
from collections import deque
from typing import Final

DAYS_SIGNED_IN: Final = 30
WRONG_PER_MINUTE: Final = 10


class NoPasswordError(Exception):
    """No password was set, so nobody could sign in."""


class TooManyWrongPasswordsError(Exception):
    """No more passwords are checked for now."""


@functools.cache
def _signing_key(password: str) -> bytes:
    """Turn the password into a key. Slow on purpose, against guessing it from a copied pass."""
    return hashlib.scrypt(
        password.encode(), salt=b"tablesleuth-sign-in", n=2**15, r=8, p=1, maxmem=2**26
    )


class SignIn:
    """Checks the password, and gives out passes that say until when someone is signed in.

    Passes are signed and not stored, so they also work while Redis or PostgreSQL is away, and in
    every copy of the API. The key is made from the password, so a new password ends all of them.
    """

    def __init__(self, password: str) -> None:
        """Use a password. Without one, nobody can sign in."""
        self._password = password
        self._wrong: deque[float] = deque(maxlen=WRONG_PER_MINUTE)

    def prepare(self) -> None:
        """Do the slow part now, instead of when the first person signs in.

        Raises:
            NoPasswordError: No password was set.
        """
        if not self._password:
            raise NoPasswordError("Set TABLESLEUTH_PASSWORD, with at least 12 characters")
        _signing_key(self._password)

    def is_password(self, given: str) -> bool:
        """Check a password.

        The limit counts everyone together: behind a load balancer all visitors can seem to have
        the same address, and what says otherwise can be forged.

        Raises:
            TooManyWrongPasswordsError: There were too many wrong ones within a minute.
        """
        now = time.monotonic()
        if len(self._wrong) == WRONG_PER_MINUTE and now - self._wrong[0] < 60:
            raise TooManyWrongPasswordsError
        right = secrets.compare_digest(given.encode(), self._password.encode())
        if right and self._password:
            return True
        self._wrong.append(now)
        return False

    def new_pass(self) -> str:
        """Return a pass for someone who gave the right password."""
        ends = str(int(time.time()) + DAYS_SIGNED_IN * 86_400)
        return f"{ends}.{self._signature(ends)}"

    def is_valid(self, given: str) -> bool:
        """Check whether a pass is one of ours and has not ended."""
        if not self._password:
            return False
        ends, _, signature = given.partition(".")
        # The signature first: only then is the rest known to be a number that we wrote.
        if not secrets.compare_digest(signature.encode(), self._signature(ends).encode()):
            return False
        return time.time() < int(ends)

    def _signature(self, ends: str) -> str:
        return hmac.new(_signing_key(self._password), ends.encode(), hashlib.sha256).hexdigest()
