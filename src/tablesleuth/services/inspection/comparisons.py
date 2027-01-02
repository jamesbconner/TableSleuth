"""Compares the stored file lists of two snapshots."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

import pyarrow as pa
import pyarrow.compute as pc

from tablesleuth.services.inspection.file_lists import read_list, size_of
from tablesleuth.services.inspection.schemas import Change

FileChange = Literal["added", "removed", "deletes changed"]

_VECTOR: Final = "deletion vector"
_KEY: Final = "key"
# Between the parts of a key. No path has it.
_GAP: Final = "\n"
# Other changes can give a column other values in files that stayed the same.
_HARMLESS: Final = {
    *("added", "dropped", "required", "optional", "comment", "default", "reordered")
}
# DuckDB compares the name of each file with each that is wanted. This many take half a minute.
_MOST_COMPARED: Final = 10_000_000


@dataclass(frozen=True)
class ChangeGroup:
    """What the entries of one kind with the same change add up to."""

    change: FileChange
    content: str
    files: int
    rows: int | None
    bytes: int


@dataclass(frozen=True)
class Comparison:
    """How the files of one snapshot differ from those of another."""

    groups: list[ChangeGroup]
    # Entries that both have. A data file whose deletes changed is not one of them.
    unchanged: int
    total: int
    # Each has a change, and how many of its rows were deleted before and after.
    files: list[dict[str, Any]]


def _with_keys(data: bytes) -> pa.Table:
    """Read a list, with text for each entry that is the same in every list that has it."""
    table = read_list(data)
    place = pc.coalesce(table["path"], pc.binary_join_element_wise("log", table["inline_id"], _GAP))
    # Iceberg can keep the deletion vectors of several data files in one file.
    vector = pc.binary_join_element_wise(place, pc.coalesce(table["applies_to"], ""), _GAP)
    key = pc.if_else(pc.equal(table["content"], _VECTOR), vector, place)
    return table.append_column(_KEY, key)


def _is_in(values: pa.ChunkedArray, others: pa.ChunkedArray) -> pa.ChunkedArray:
    return pc.is_in(values, value_set=others.combine_chunks())


def _only_in(table: pa.Table, other: pa.Table) -> pa.Table:
    return table.filter(pc.invert(_is_in(table[_KEY], other[_KEY])))


def _paths(table: pa.Table) -> pa.ChunkedArray:
    return table.filter(pc.equal(table["content"], "data"))["path"]


def _split(entries: pa.Table, kept: pa.ChunkedArray) -> tuple[pa.Table, pa.ChunkedArray]:
    """Take out the deletion vectors of data files that both lists have.

    Returns:
        The other entries, and the data files of those that were taken out.
    """
    of_kept = pc.and_(pc.equal(entries["content"], _VECTOR), _is_in(entries["applies_to"], kept))
    return entries.filter(pc.invert(of_kept)), entries.filter(of_kept)["applies_to"]


def _groups(changed: pa.Table) -> list[ChangeGroup]:
    found = []
    kinds = changed.group_by(["change", "content"], use_threads=False).aggregate([])
    for kind in kinds.to_pylist():
        same = pc.and_(*(pc.equal(changed[name], value) for name, value in kind.items()))
        entries = changed.filter(same)
        # Without a number for each entry, there is no total.
        rows = pc.sum(entries["rows"], skip_nulls=False).as_py()
        found.append(ChangeGroup(**kind, files=len(entries), rows=rows, bytes=size_of(entries)))
    return found


def _deleted_rows(table: pa.Table, paths: list[str]) -> dict[str, int]:
    """Return how many rows the deletion vectors of some data files delete."""
    vectors = table.filter(
        pc.and_(
            pc.equal(table["content"], _VECTOR),
            pc.is_in(table["applies_to"], value_set=pa.array(paths, pa.string())),
        )
    )
    return dict(zip(vectors["applies_to"].to_pylist(), vectors["rows"].to_pylist(), strict=True))


def compare_files(
    before: bytes, after: bytes, change: FileChange | None, limit: int, offset: int
) -> Comparison:
    """Compare two stored lists.

    Args:
        before: The first list.
        after: The second list.
        change: Returns only files with this change. The totals are always those of every change.
        limit: The most files to return.
        offset: How many to skip.
    """
    old, new = _with_keys(before), _with_keys(after)
    old_paths, new_paths = _paths(old), _paths(new)
    kept = old_paths.filter(_is_in(old_paths, new_paths))
    added, gained = _split(_only_in(new, old), kept)
    removed, lost = _split(_only_in(old, new), kept)
    touched = pa.chunked_array([*gained.chunks, *lost.chunks], pa.string())
    parts: dict[FileChange, pa.Table] = {
        "added": added,
        "removed": removed,
        "deletes changed": new.filter(
            pc.and_(pc.equal(new["content"], "data"), _is_in(new["path"], touched))
        ),
    }
    labelled = [
        part.append_column("change", pa.array([name] * len(part), pa.string()))
        for name, part in parts.items()
    ]
    changed = pa.concat_tables(labelled)

    found = changed.filter(pc.equal(changed["change"], change)) if change else changed
    order = [(name, "ascending") for name in ("change", "content", "path")]
    page = found.take(pc.sort_indices(found, sort_keys=order).slice(offset, limit)).to_pylist()
    paths = [file["path"] for file in page if file["change"] == "deletes changed"]
    deleted = [_deleted_rows(table, paths) for table in (old, new)]
    for file in page:
        counts = [rows.get(file["path"], 0) for rows in deleted]
        known = counts if file["change"] == "deletes changed" else [None, None]
        file["deleted_before"], file["deleted_after"] = known

    vectors = pc.and_(pc.equal(new["content"], _VECTOR), _is_in(new["applies_to"], touched))
    different = len(added) + len(parts["deletes changed"]) + (pc.sum(vectors).as_py() or 0)
    unchanged = len(new) - different
    return Comparison(_groups(changed), unchanged, len(found), page)


@dataclass(frozen=True)
class FilesToRead:
    """The files that can have rows which only one of two snapshots has."""

    # Paths of data files as the table writes them. None means all of them.
    before: list[str] | None
    after: list[str] | None
    files: int
    # With the deletes for these files.
    bytes: int


def _keeps_values(changes: Sequence[Change] | None) -> bool:
    """Tell whether a file that both have gives the same values in every column both have."""
    if changes is None:
        return False
    names = {
        kind: {each.column for each in changes if each.kind == kind}
        for kind in ("added", "dropped")
    }
    return all(
        each.kind in _HARMLESS and "." not in (each.column or "") for each in changes
    ) and names["added"].isdisjoint(names["dropped"])


def _all_files(old: pa.Table, new: pa.Table) -> FilesToRead:
    files = len(_paths(old)) + len(_paths(new))
    return FilesToRead(None, None, files, size_of(old) + size_of(new))


def files_to_read(
    before: bytes, after: bytes, schema_changes: Sequence[Change] | None
) -> FilesToRead:
    """Return the files to read to find each row that only one of two snapshots has.

    Args:
        before: The first stored list.
        after: The second stored list.
        schema_changes: How the schemas differ, or None if that isn't known.
    """
    tables = _with_keys(before), _with_keys(after)
    old, new = tables
    changed = pa.concat_tables([_only_in(old, new), _only_in(new, old)])
    deletes = changed.filter(pc.not_equal(changed["content"], "data"))["applies_to"]
    # Some delete files don't say which data files they are for.
    known = deletes.null_count == 0 and all(
        pc.count_distinct(_paths(each)).as_py() == len(_paths(each)) for each in tables
    )
    if not known or not _keeps_values(schema_changes):
        return _all_files(old, new)
    lists, size = [], 0
    for table, other in ((old, new), (new, old)):
        paths = _paths(table)
        wanted = paths.filter(
            pc.or_(pc.invert(_is_in(paths, _paths(other))), _is_in(paths, deletes))
        )
        if len(wanted) * len(paths) > _MOST_COMPARED:
            return _all_files(old, new)
        lists.append(wanted.to_pylist())
        size += size_of(
            table.filter(
                pc.or_(
                    pc.and_(pc.equal(table["content"], "data"), _is_in(table["path"], wanted)),
                    pc.fill_null(_is_in(table["applies_to"], wanted), fill_value=False),
                )
            )
        )
    return FilesToRead(lists[0], lists[1], sum(map(len, lists)), size)
