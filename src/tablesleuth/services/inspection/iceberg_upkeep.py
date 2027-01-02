"""Finds the files of an Iceberg table that the current snapshot doesn't have."""

from collections.abc import Collection
from threading import Lock
from typing import Final

from pyiceberg.manifest import ManifestFile
from pyiceberg.table import Table

from tablesleuth.services.findings import Unused
from tablesleuth.services.inspection.iceberg import list_manifests, live_files

# Of snapshots, and of manifests. Each takes one or two tenths of a second on S3, and six are read
# at the same time.
MOST_READS: Final = 1000
# In all manifests together. It takes about 20 seconds.
MOST_FILES: Final = 1_000_000

_CURRENT: Final = 1
_KEPT: Final = 2


class OldFileSearch:
    """Goes through the manifests of every snapshot, each once.

    A file is old when it isn't in the current snapshot. Expiring deletes those that aren't in any
    snapshot that is kept. A manifest also names files that its snapshot removed, which don't
    count, because the snapshot doesn't use them.

    Several threads can list and read at the same time.
    """

    def __init__(self, table: Table, current: str | None, expired: Collection[str]) -> None:
        """Say what to look for.

        Args:
            table: The table.
            current: The current snapshot.
            expired: The snapshots that expiring would remove.
        """
        self.snapshots = [str(each.snapshot_id) for each in table.snapshots()]
        self.manifests: dict[str, ManifestFile] = {}
        self._table, self._current, self._expired = table, current, expired
        # Whether the current snapshot has it, and whether one that is kept does.
        self._uses: dict[str, int] = {}
        self._files: dict[str, tuple[int, int]] = {}
        self._read = 0
        self._lock = Lock()

    def too_many(self) -> str | None:
        """Return what there is too much of to look at it all."""
        if len(self.snapshots) > MOST_READS:
            return "snapshots"
        if len(self.manifests) > MOST_READS:
            return "manifests"
        return "files" if self._read > MOST_FILES else None

    def list(self, snapshot: str) -> None:
        """Find out which manifests a snapshot has."""
        if self.too_many():
            return
        found = list_manifests(self._table, snapshot)
        use = (snapshot == self._current) * _CURRENT | (snapshot not in self._expired) * _KEPT
        with self._lock:
            for each in found:
                self.manifests[each.manifest_path] = each
                self._uses[each.manifest_path] = self._uses.get(each.manifest_path, 0) | use

    def read(self, manifest: ManifestFile) -> None:
        """Read one manifest."""
        if self.too_many():
            return
        found: dict[str, int] = {}
        for file in live_files(self._table, manifest):
            # Several deletion vectors can be in one file.
            found[file.file_path] = file.file_size_in_bytes
            if self._read + len(found) > MOST_FILES:
                break
        use = self._uses[manifest.manifest_path]
        with self._lock:
            self._read += len(found)
            for path, size in found.items():
                self._files[path] = size, self._files.get(path, (0, 0))[1] | use

    def _without(self, use: int) -> Unused:
        sizes = [size for size, uses in self._files.values() if not uses & use]
        return Unused(len(sizes), sum(sizes))

    def old(self) -> Unused:
        """Return the files that the current snapshot doesn't have."""
        return self._without(_CURRENT)

    def expired(self) -> Unused:
        """Return the files that expiring would delete."""
        return self._without(_KEPT)
