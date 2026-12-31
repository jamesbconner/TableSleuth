"""Looks at a path, and returns what is there: a Parquet file or a folder."""

from typing import Final

from pyarrow.fs import FileInfo, FileSelector, FileSystem, FileType

from tablesleuth.schemas.parquet import FolderEntry, ParquetFile, ParquetFolder
from tablesleuth.schemas.tables import CatalogSource, TableFormat
from tablesleuth.services.connections import ConnectionFailedError, NotFoundError
from tablesleuth.services.connections.catalogs import open_reader
from tablesleuth.services.connections.run import call
from tablesleuth.services.parquet.footer import UnreadableError, read_footer
from tablesleuth.services.parquet.isolated import describe_safely
from tablesleuth.services.storage import rules

ENTRIES_SHOWN: Final = 1000


def _file(filesystem: FileSystem, info: FileInfo, path: str, group: int | None) -> ParquetFile:
    try:
        with filesystem.open_input_file(info.path) as file:
            footer = read_footer(file, info.size)
        found = describe_safely(footer, group)
    except UnreadableError as exc:
        raise ConnectionFailedError(str(exc)) from None
    if group is not None and group >= len(found.row_groups):
        raise NotFoundError("The file has no such row group")
    return ParquetFile(
        kind="file",
        path=path,
        bytes=info.size,
        rows=found.rows,
        written_by=found.written_by,
        format_version=found.format_version,
        footer_bytes=len(footer),
        names=found.names,
        row_groups=found.row_groups,
        columns=found.columns,
        variants=found.variants,
    )


def _table_in(folders: set[str]) -> TableFormat | None:
    if "_delta_log" in folders:
        return "delta"
    return "iceberg" if "metadata" in folders else None


def _folder(filesystem: FileSystem, info: FileInfo, path: str) -> ParquetFolder:
    found = filesystem.get_file_info(FileSelector(info.path))
    # Engines leave these out too. They are for logs, marks and files that are being written.
    shown = [each for each in found if not each.base_name.startswith(("_", "."))]
    shown.sort(key=lambda each: (each.type != FileType.Directory, each.base_name))
    files = [each for each in shown if each.type == FileType.File]
    return ParquetFolder(
        kind="folder",
        path=path,
        table=_table_in({each.base_name for each in found if each.type == FileType.Directory}),
        folders=len(shown) - len(files),
        files=len(files),
        bytes=sum(each.size for each in files),
        hidden=len(found) - len(shown),
        entries=[
            FolderEntry(
                name=each.base_name,
                path=f"{path.rstrip('/')}/{each.base_name}",
                bytes=each.size if each.type == FileType.File else None,
                changed_at=each.mtime if each.type == FileType.File else None,
            )
            for each in shown[:ENTRIES_SHOWN]
        ],
    )


async def look(
    path: str,
    group: int | None = None,
    catalog: str | None = None,
    table: CatalogSource | None = None,
) -> ParquetFile | ParquetFolder:
    """Describe the Parquet file or list the folder at a path.

    Args:
        path: On S3 or in the local tables folder.
        group: Describe the columns of only this row group.
        catalog: Read with this catalog's settings.
        table: Read as this table's files are read, which can need credentials of its own.

    Raises:
        ConnectionFailedError: It can't be read, or it is a file of another kind.
        NotFoundError: There is nothing at this path.
    """

    def work() -> ParquetFile | ParquetFolder:
        location = rules().resolve(path).rstrip("/")
        io = open_reader(catalog, table)
        # Not PyIceberg's parser, which cuts a name off at "?" or "#".
        on_s3 = location.startswith("s3://")
        place = location.removeprefix("s3://")
        filesystem = io.fs_by_scheme(
            "s3" if on_s3 else "file", place.split("/")[0] if on_s3 else ""
        )
        info = filesystem.get_file_info(place)
        if info.type == FileType.File:
            return _file(filesystem, info, path, group)
        if info.type == FileType.Directory:
            return _folder(filesystem, info, path)
        raise NotFoundError("There is no file or folder at this path")

    return await call("Parquet", work)
