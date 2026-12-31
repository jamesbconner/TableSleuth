"""Explains why a catalog or AWS can't be used, without repeating what a library said.

Their messages can contain paths, account ids and addresses. Those only go to the log.
"""

from typing import Final

from botocore import exceptions as aws
from pyiceberg import exceptions as iceberg
from requests import exceptions as web
from sqlalchemy.exc import DatabaseError

from tablesleuth.services.storage import LocationError


class ConnectionFailedError(Exception):
    """A catalog or AWS can't be used. The message is safe to show."""


class NotFoundError(Exception):
    """There is no such catalog or namespace. The message is safe to show."""


NO_CREDENTIALS: Final = "No AWS credentials were found. AWS_CONFIG_DIR sets the folder with them"
EXPIRED: Final = "The AWS credentials have expired. Sign in again"
REFUSED: Final = "The credentials were not accepted"
NO_PERMISSION: Final = "These credentials have no permission for this"
NOT_REACHABLE: Final = "Not reachable"
UNKNOWN: Final = "Failed for an unexpected reason. The log has the details"

_BY_TYPE: Final[list[tuple[tuple[type[Exception], ...], str]]] = [
    ((aws.NoCredentialsError, aws.PartialCredentialsError), NO_CREDENTIALS),
    ((aws.ProfileNotFound,), "The AWS profile doesn't exist. AWS_PROFILE sets its name"),
    (
        (aws.NoRegionError,),
        "No AWS region is set. Add client.region to the catalog, or set AWS_REGION",
    ),
    (
        (aws.SSOError, aws.TokenRetrievalError, iceberg.AuthorizationExpiredError),
        EXPIRED,
    ),
    ((iceberg.UnauthorizedError, iceberg.OAuthError), REFUSED),
    ((iceberg.ForbiddenError,), NO_PERMISSION),
    (
        (
            TimeoutError,
            web.Timeout,
            web.ConnectionError,
            aws.ConnectionError,
            aws.HTTPClientError,
            iceberg.ServiceUnavailableError,
        ),
        NOT_REACHABLE,
    ),
    ((FileNotFoundError,), "A file or folder of this table doesn't exist"),
    ((PermissionError,), NO_PERMISSION),
    ((DatabaseError,), "The file can't be read as an Iceberg catalog"),
]

# Parts of the codes that AWS services use for the same thing. The first match counts.
_BY_AWS_CODE: Final = [
    ("Expired", EXPIRED),
    ("AccessDenied", NO_PERMISSION),
    ("InvalidClientTokenId", REFUSED),
    ("InvalidAccessKeyId", REFUSED),
    ("UnrecognizedClient", REFUSED),
    ("Signature", REFUSED),
]


# Reading from S3 fails with an OSError, where only the text says why. The first match counts.
_BY_TEXT: Final = [
    ("expired", EXPIRED),
    ("INVALID_ACCESS_KEY_ID", REFUSED),
    ("SIGNATURE", REFUSED),
    ("ACCESS_DENIED", NO_PERMISSION),
    ("necessary privileges", NO_PERMISSION),
    ("HTTP status 400", "S3 refused the request. The AWS credentials may have expired"),
    ("NETWORK_CONNECTION", NOT_REACHABLE),
    ("Bucket", "There is no such bucket"),
]


def on_one_line(text: str) -> str:
    """Return a text for the log, where names from outside must not fake lines."""
    # The second step would replace line breaks too, but CodeQL only knows the first one.
    text = text.replace("\r\n", " ").replace("\n", " ")
    return "".join(each if each.isprintable() else " " for each in text)


def explain(error: Exception) -> str:
    """Return what the user should know about an error."""
    if isinstance(error, (ConnectionFailedError, LocationError)):
        return str(error)
    if isinstance(error, aws.ClientError):
        code = error.response.get("Error", {}).get("Code", "")
        return next((text for part, text in _BY_AWS_CODE if part in code), UNKNOWN)
    # S3 Tables answers "forbidden" for all of these, and only the text tells them apart.
    if isinstance(error, iceberg.ForbiddenError):
        text = str(error)
        if "expired" in text:
            return EXPIRED
        if "security token" in text or "signature" in text:
            return REFUSED
    for types, text in _BY_TYPE:
        if isinstance(error, types):
            return text
    if isinstance(error, OSError):
        return next((text for part, text in _BY_TEXT if part in str(error)), UNKNOWN)
    return UNKNOWN
