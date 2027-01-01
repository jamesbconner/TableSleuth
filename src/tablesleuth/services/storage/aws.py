"""One way to find AWS credentials, for every library that reads from AWS.

Each library looks for them in its own way, and not all know about sign-ins and profiles. So
botocore finds them, and the others get the result.
"""

import os
from functools import cache
from typing import Final

import botocore.session
from botocore.config import Config
from pyarrow.fs import resolve_s3_region
from pyiceberg.typedef import EMPTY_DICT, Properties

CONNECT_SECONDS: Final = 5
READ_SECONDS: Final = 15

# With any of these, the user's catalog file already says how to sign in to S3.
_OWN_SIGN_IN: Final = (
    "s3.access-key-id",
    "client.access-key-id",
    "s3.role-arn",
    "client.role-arn",
    "s3.anonymous",
)


def aws_session(profile: str | None = None) -> botocore.session.Session:
    """Return an AWS session whose clients give up instead of waiting for minutes."""
    session = botocore.session.Session(profile=profile)
    session.set_default_client_config(
        Config(
            connect_timeout=CONNECT_SECONDS,
            read_timeout=READ_SECONDS,
            retries={"max_attempts": 1, "mode": "standard"},
        )
    )
    # Other AWS tools read AWS_REGION, but botocore only knows AWS_DEFAULT_REGION.
    if region := os.environ.get("AWS_REGION"):
        session.set_config_variable("region", region)
    return session


def without_empty(properties: Properties) -> Properties:
    """Leave out properties without a value, which some catalog files have as placeholders.

    They would otherwise replace the credentials that were found.
    """
    return {name: value for name, value in properties.items() if value not in ("", None)}


def s3_defaults(properties: Properties) -> Properties:
    """Return the settings for PyIceberg's S3 access that a catalog's properties leave open."""
    found: Properties = {
        "s3.connect-timeout": str(CONNECT_SECONDS),
        "s3.request-timeout": str(READ_SECONDS),
    }
    if any(properties.get(name) for name in _OWN_SIGN_IN):
        return found
    profile = properties.get("s3.profile-name") or properties.get("client.profile-name")
    if credentials := aws_session(profile).get_credentials():
        keys = credentials.get_frozen_credentials()
        found |= {"s3.access-key-id": keys.access_key, "s3.secret-access-key": keys.secret_key}
        if keys.token:
            found["s3.session-token"] = keys.token
    return found


@cache
def bucket_region(bucket: str) -> str:
    """Return the region that a bucket is in."""
    return str(resolve_s3_region(bucket))


def delta_options(location: str, properties: Properties = EMPTY_DICT) -> dict[str, str]:
    """Return the settings with which delta-rs reads a location. Empty for local folders.

    Args:
        location: The table's folder, after checking that it may be read.
        properties: The settings for S3 of its catalog, if it is from one.
    """
    if not location.startswith("s3://"):
        return {}
    options = {
        "AWS_REGION": bucket_region(location.removeprefix("s3://").split("/")[0]),
        "connect_timeout": f"{CONNECT_SECONDS}s",
        "timeout": f"{READ_SECONDS}s",
        "max_retries": "1",
    }
    given = {**s3_defaults(properties), **without_empty(properties)}
    for name in ("access-key-id", "secret-access-key", "session-token"):
        if value := given.get(f"s3.{name}") or given.get(f"client.{name}"):
            options[f"AWS_{name.replace('-', '_').upper()}"] = str(value)
    return options
