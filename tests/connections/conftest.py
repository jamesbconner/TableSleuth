"""A catalog file for each test, and an AWS that has no credentials unless a test adds them."""

import pytest


@pytest.fixture(autouse=True)
def aws_settings(tmp_path, monkeypatch):
    """Keep the settings and credentials of whoever runs the tests out of them."""
    for name in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY", "SESSION_TOKEN", "PROFILE", "REGION"):
        monkeypatch.delenv(f"AWS_{name}", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "no-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "no-credentials"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")


@pytest.fixture
def aws_keys(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_REGION", "us-east-1")


@pytest.fixture
def catalog_file(tmp_path, monkeypatch):
    """Write the user's catalog file."""
    folder = tmp_path / "config"
    folder.mkdir()
    monkeypatch.setenv("PYICEBERG_HOME", str(folder))

    def write(text: str) -> None:
        (folder / ".pyiceberg.yaml").write_text(text, encoding="utf-8")

    return write
