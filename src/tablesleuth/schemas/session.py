"""Models for signing in."""

from pydantic import BaseModel, Field, SecretStr


class Password(BaseModel):
    """What someone signs in with."""

    password: SecretStr = Field(max_length=1000)


class Session(BaseModel):
    """Whether this browser is signed in."""

    signed_in: bool
