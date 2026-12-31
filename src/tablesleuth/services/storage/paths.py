"""Decides which locations may be read, and where they are on this machine.

Every location goes through here, also the ones written inside a table's metadata. A table from
somewhere else could name any file, and a table from another machine names folders that don't
exist here.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Self

from tablesleuth.config import settings

# The name of a bucket becomes part of the address that signed requests go to, so nothing that means
# something in an address is allowed in it. Old buckets can have capitals and underscores.
_BUCKET = re.compile(r"s3://[a-z0-9][a-z0-9._-]{1,254}(/|$)", re.IGNORECASE | re.ASCII)
_S3 = re.compile(r"s3[an]?://(?=[^/])", re.IGNORECASE)
# file:/a, file:///a and file://localhost/a, which are all written by some engine.
_FILE = re.compile(r"file:(?://(?:localhost)?(?=/))?(?!//)", re.IGNORECASE)
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]+:", re.IGNORECASE)
_DRIVE = re.compile(r"[a-z]:", re.IGNORECASE)
_SLASH_DRIVE = re.compile(r"/(?=[a-z]:/)", re.IGNORECASE)


class LocationError(Exception):
    """A location may not be read. The message is safe to show, and doesn't repeat the location."""


@dataclass(frozen=True)
class _Folder:
    """A folder that may be read, and the name for it that tables use in their metadata."""

    recorded: str
    actual: Path

    def find(self, location: str) -> Path | None:
        """Translate a location inside this folder, or return None if it is somewhere else."""
        recorded = self.recorded
        beginning = location[: len(recorded)]
        # Windows ignores case.
        same = (
            beginning.lower() == recorded.lower()
            if _DRIVE.match(recorded)
            else beginning == recorded
        )
        rest = location[len(recorded) :]
        if not same or (rest and not rest.startswith("/")):
            return None
        return self.actual / rest.lstrip("/")


def _plain(path: str) -> str:
    return path.strip().replace("\\", "/").removeprefix("./").rstrip("/")


@dataclass(frozen=True)
class LocationRules:
    """The local folders that may be read. Locations on S3 are left to AWS's permissions."""

    folders: tuple[_Folder, ...]

    @property
    def actual_folders(self) -> list[str]:
        """The folders on this machine, with forward slashes."""
        return sorted({folder.actual.as_posix() for folder in self.folders})

    @classmethod
    def parse(cls, text: str) -> Self:
        """Read the ``LOCAL_FOLDERS`` setting.

        Args:
            text: Folders separated by semicolons, each as ``recorded=actual``, for example
                ``D:/tables=/tables``. Just ``actual`` means that both are the same.
        """
        folders: list[_Folder] = []
        for entry in filter(None, (part.strip() for part in text.split(";"))):
            recorded, _, actual = entry.rpartition("=")
            if not actual.strip():
                raise ValueError("LOCAL_FOLDERS has an entry without a folder")
            folder = Path(actual.strip()).resolve()
            if folder == Path(folder.anchor):
                raise ValueError("LOCAL_FOLDERS can't contain a whole drive")
            names = {_plain(recorded), _plain(actual), folder.as_posix()} - {""}
            folders.extend(_Folder(name, folder) for name in names)
        # The longest first, so that a folder inside another one wins.
        return cls(tuple(sorted(folders, key=lambda f: len(f.recorded), reverse=True)))

    def resolve(self, location: str) -> str:
        """Return where to read a location, after checking that it may be read.

        Args:
            location: An S3 address or a local path, as entered by the user or as recorded in a
                table's metadata.

        Returns:
            An ``s3://`` address, or a full local path with forward slashes.

        Raises:
            LocationError: The location is of an unsupported kind or outside the allowed folders.
        """
        if any(ord(character) < 32 for character in location):
            raise LocationError("This location contains characters that are not allowed")
        if _S3.match(location):
            address = _S3.sub("s3://", location, count=1)
            if not _BUCKET.match(address):
                raise LocationError("This is not the name of an S3 bucket")
            return address

        path = _SLASH_DRIVE.sub("", _plain(_FILE.sub("", location, count=1)))
        if _SCHEME.match(path):
            raise LocationError("Only local folders and S3 are supported")
        for folder in self.folders:
            if (found := folder.find(path)) is not None:
                # Follows links and "..", which could lead out of the folder.
                actual = found.resolve()
                if any(actual.is_relative_to(allowed.actual) for allowed in self.folders):
                    return actual.as_posix()
                break
        raise LocationError(
            "This path is outside the folders that TableSleuth may read. "
            "LOCAL_TABLES_DIR and PATH_MAPPING set them"
        )


@cache
def rules() -> LocationRules:
    """Return the rules from the application's settings."""
    return LocationRules.parse(settings.local_folders)
