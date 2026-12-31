"""Keeps secrets in a table's properties out of what is stored."""

import json

import pytest

from tablesleuth.services.inspection.delta import _without_secrets
from tablesleuth.services.inspection.facts import without_secrets


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("s3.secret-access-key", "x"),
        ("s3.access-key-id", "x"),
        ("s3.sse.key", "x"),
        ("adls.account-key", "x"),
        ("adls.connection-string", "x"),
        ("adls.sas-token.account", "x"),
        ("fs.azure.account.key.x.dfs.core.windows.net", "x"),
        ("fs.azure.sas.container", "x"),
        ("rest.auth.header", "x"),
        ("uri", "postgresql://me:abc@host/db"),
        ("where", "DefaultEndpointsProtocol=https;AccountKey=abc"),
        ("link", "https://lake/file?a=1&sig=abc"),
        ("pem", "-----BEGIN PRIVATE KEY-----"),
    ],
)
def test_secrets_are_hidden(name, value):
    assert without_secrets({name: value}) == {name: "Hidden"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("write.metadata.delete-after-commit.enabled", "true"),
        ("write.data.path", "s3://lake/data"),
        ("delta.columnMapping.maxColumnId", "3"),
        ("author", "me@example.com"),
        ("comment", "Orders by primary key"),
    ],
)
def test_other_properties_are_shown(name, value):
    assert without_secrets({name: value}) == {name: value}


@pytest.mark.parametrize("form", [json.dumps, dict])
def test_a_commit_that_sets_a_secret(form):
    properties = {"adls.account-key": "abc", "delta.appendOnly": "true"}
    info = {
        "operation": "SET TBLPROPERTIES",
        "operationParameters": {"properties": form(properties)},
    }
    assert _without_secrets(info) == {
        "operation": "SET TBLPROPERTIES",
        "operationParameters": {
            "properties": {"adls.account-key": "Hidden", "delta.appendOnly": "true"}
        },
    }


@pytest.mark.parametrize("properties", ["not json", "[1]"])
def test_properties_in_an_unknown_form_are_hidden(properties):
    found = _without_secrets({"operationParameters": {"properties": properties}})
    assert found == {"operationParameters": {"properties": "Hidden"}}


def test_a_commit_without_properties_stays_as_it_is():
    for info in ({}, {"operationParameters": {"mode": "Append"}}):
        assert _without_secrets(info) == info
