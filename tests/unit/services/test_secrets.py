"""Keeps secrets in a table's properties out of what is stored."""

import pytest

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
        ("header.Authorization", "x"),
        ("header.x", "Bearer abcdefgh.ijklmnop"),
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
        ("comment", "Basic orders"),
        ("authors", "me and you"),
        ("comment", "Orders by primary key"),
    ],
)
def test_other_properties_are_shown(name, value):
    assert without_secrets({name: value}) == {name: value}
