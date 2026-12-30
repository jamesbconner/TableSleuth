"""Tests for the AWS check and the explanations of its errors."""

import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from tablesleuth.services.connections import aws, check_aws, errors


async def test_working_credentials_need_no_region(aws_keys, monkeypatch):
    monkeypatch.delenv("AWS_REGION")
    with mock_aws():
        assert (await check_aws()).state == "ok"


async def test_no_credentials_is_not_a_failure():
    assert (await check_aws()).model_dump() == {"state": "not_set_up", "error": None}


async def test_a_missing_profile(monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "secret-name")
    status = await check_aws()
    assert status.state == "failed"
    assert "profile doesn't exist" in status.error
    assert "secret-name" not in status.error


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("ExpiredToken", errors.EXPIRED),
        ("ExpiredTokenException", errors.EXPIRED),
        ("AccessDeniedException", errors.NO_PERMISSION),
        ("InvalidClientTokenId", errors.REFUSED),
        ("UnrecognizedClientException", errors.REFUSED),
        ("InvalidSignatureException", errors.REFUSED),
        ("Other", errors.UNKNOWN),
    ],
)
async def test_refusals_are_explained_without_details(monkeypatch, code, message):
    def refuse():
        raise ClientError({"Error": {"Code": code, "Message": "123456789012"}}, "X")

    monkeypatch.setattr(aws, "_identify", refuse)
    assert (await check_aws()).error == message
