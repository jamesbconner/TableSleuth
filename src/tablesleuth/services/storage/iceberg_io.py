"""Opens Iceberg tables without letting them choose what is read, or how."""

from typing import NoReturn

from pyarrow.fs import FileSystem
from pyiceberg.catalog.noop import NoopCatalog
from pyiceberg.io import InputFile, OutputFile
from pyiceberg.io.pyarrow import PyArrowFile, PyArrowFileIO
from pyiceberg.serializers import FromInputFile
from pyiceberg.table import StaticTable
from pyiceberg.typedef import EMPTY_DICT, Properties

from tablesleuth.services.storage.aws import s3_defaults, without_empty
from tablesleuth.services.storage.paths import rules


class ReadOnlyFileIO(PyArrowFileIO):
    """Reads allowed locations only, and never writes or deletes.

    PyIceberg normally lets a table's own properties name the class that reads it. So always hand
    this one to the table directly.
    """

    def _initialize_s3_fs(self, netloc: str | None) -> FileSystem:
        self.properties = {**s3_defaults(self.properties), **without_empty(self.properties)}
        return super()._initialize_s3_fs(netloc)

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
