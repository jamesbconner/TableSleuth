"""Opens Iceberg tables without letting them choose what is read, or how."""

from typing import Any, NoReturn

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from pyarrow.fs import FileSystem
from pyiceberg.catalog.noop import NoopCatalog
from pyiceberg.io import InputFile, OutputFile
from pyiceberg.io.pyarrow import PyArrowFile, PyArrowFileIO
from pyiceberg.serializers import FromInputFile
from pyiceberg.table import StaticTable
from pyiceberg.typedef import EMPTY_DICT, Properties
from pyiceberg.utils.properties import property_as_bool

from tablesleuth.services.storage.aws import (
    aws_session,
    bucket_region,
    s3_defaults,
    without_empty,
)
from tablesleuth.services.storage.paths import rules


class ReadOnlyFileIO(PyArrowFileIO):
    """Reads allowed locations only, and never writes or deletes.

    PyIceberg normally lets a table's own properties name the class that reads it. So always hand
    this one to the table directly.
    """

    def _initialize_s3_fs(self, netloc: str | None) -> FileSystem:
        self.properties = {**s3_defaults(self.properties), **without_empty(self.properties)}
        return super()._initialize_s3_fs(netloc)

    def s3_client(self, bucket: str) -> Any | None:
        """Return AWS's own client with the same sign-in, for what PyArrow can't do.

        Nothing for a sign-in through a role, which only PyArrow does.
        """
        given = {**s3_defaults(self.properties), **without_empty(self.properties)}

        def first(name: str) -> str | None:
            return given.get(f"s3.{name}") or given.get(f"client.{name}")

        if first("role-arn") or given.get("s3.proxy-uri"):
            return None
        endpoint = given.get("s3.endpoint")
        # As PyArrow does: the name of a bucket is only part of the host on AWS itself.
        virtual = not endpoint or property_as_bool(given, "s3.force-virtual-addressing", False)
        config = Config(s3={"addressing_style": "auto" if virtual else "path"})
        if property_as_bool(given, "s3.anonymous", False):
            config = config.merge(Config(signature_version=UNSIGNED))
        return boto3.Session(botocore_session=aws_session()).client(
            "s3",
            region_name=first("region") or bucket_region(bucket),
            endpoint_url=endpoint,
            aws_access_key_id=first("access-key-id"),
            aws_secret_access_key=first("secret-access-key"),
            aws_session_token=first("session-token"),
            config=config,
        )

    def new_input(self, location: str) -> PyArrowFile:
        """Open a file for reading, wherever the table was when the location was recorded."""
        return super().new_input(rules().resolve(location))

    def new_output(self, location: str) -> NoReturn:
        """Refuse to write."""
        raise PermissionError("TableSleuth never writes to a table")

    def delete(self, location: str | InputFile | OutputFile) -> NoReturn:
        """Refuse to delete."""
        raise PermissionError("TableSleuth never deletes a table's files")


def open_iceberg_metadata(location: str, properties: Properties = EMPTY_DICT) -> StaticTable:
    """Open an Iceberg table from its metadata file, without a catalog.

    Args:
        location: The table's ``metadata.json`` file.
        properties: Settings for reading, such as ``s3.region``. The table's own properties are
            not used for this.

    Raises:
        LocationError: The file may not be read.
    """
    io = ReadOnlyFileIO(properties)
    return StaticTable(
        identifier=("static-table", location),
        metadata=FromInputFile.table_metadata(io.new_input(location)),
        metadata_location=location,
        io=io,
        catalog=NoopCatalog("static-table"),
    )
