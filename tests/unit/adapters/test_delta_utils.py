"""Tests for turning a Delta table URI into a filesystem and path."""

from unittest.mock import patch

from tablesleuth.services.formats import delta_utils


def test_s3_storage_options_use_pyarrow_names():
    options = {
        "AWS_ACCESS_KEY_ID": "id",
        "AWS_SECRET_ACCESS_KEY": "secret",
        "AWS_ENDPOINT_URL": "http://localhost:9000",
        "AWS_ALLOW_HTTP": "true",
    }
    with patch.object(delta_utils, "pafs_module") as fs:
        fs.FileSystem.from_uri.return_value = ("default filesystem", "bucket/table")
        filesystem, path = delta_utils.get_filesystem_and_path("s3://bucket/table", options)

    fs.S3FileSystem.assert_called_once_with(
        access_key="id", secret_key="secret", endpoint_override="http://localhost:9000"
    )
    assert (filesystem, path) == (fs.S3FileSystem.return_value, "bucket/table")


def test_s3_without_known_options_keeps_the_default_filesystem():
    with patch.object(delta_utils, "pafs_module") as fs:
        fs.FileSystem.from_uri.return_value = ("default filesystem", "bucket/table")
        result = delta_utils.get_filesystem_and_path(
            "s3://bucket/table", {"AWS_ALLOW_HTTP": "true"}
        )

    assert result == ("default filesystem", "bucket/table")
