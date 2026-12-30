"""Checks whether AWS accepts the credentials."""

import boto3

from tablesleuth.schemas.connections import AwsStatus
from tablesleuth.services.connections.errors import ConnectionFailedError
from tablesleuth.services.connections.run import call
from tablesleuth.services.storage.aws import aws_session


def _identify() -> bool:
    """Ask AWS who we are, which needs no permission. False means there are no credentials."""
    session = boto3.Session(botocore_session=aws_session())
    if session.get_credentials() is None:
        return False
    # Any region will do for this question.
    session.client("sts", region_name=session.region_name or "us-east-1").get_caller_identity()
    return True


async def check_aws() -> AwsStatus:
    """Report whether AWS can be used. Having no credentials is fine for local tables."""
    try:
        return AwsStatus(state="ok" if await call("AWS", _identify) else "not_set_up")
    except ConnectionFailedError as exc:
        return AwsStatus(state="failed", error=str(exc))
