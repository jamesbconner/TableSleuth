"""Describes the columns of a schema, and finds what changed from one schema to the next.

Iceberg and Delta describe their schemas in different forms. Both are understood here.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

Fields = list[dict[str, Any]]
ChangeKind = Literal[
    "added",
    "dropped",
    "renamed",
    "type",
    "required",
    "optional",
    "comment",
    "default",
    "reordered",
]


# First: the table's first version. Oldest: the oldest whose schema is known.
# In: this version has the change. By: the versions just before it were not read.
# After: some time after this version, which is the last with a known schema.
When = Literal["first", "oldest", "in", "by", "after"]


@dataclass(frozen=True)
class Column:
    """One column, or one field inside a nested column."""

    # Stays the same when it is renamed. Delta only has it with column mapping.
    id: int | None
    name: str
    path: str
    type: str
    required: bool
    comment: str | None
    default: str | None
    parent: Column | None = field(default=None, repr=False)

    @property
    def nested(self) -> bool:
        """Whether it is a field inside another column."""
        return self.parent is not None


@dataclass(frozen=True)
class Change:
    """One difference between two schemas."""

    kind: ChangeKind
    # The path in the newer schema, or in the older one for a dropped column.
    column: str | None
    before: str | None = None
    after: str | None = None


def _type_name(kind: Any) -> str:
    if isinstance(kind, str):
        return kind
    match kind["type"]:
        case "list":
            return f"list<{_type_name(kind['element'])}>"
        case "array":
            return f"array<{_type_name(kind['elementType'])}>"
        case "map":
            key, value = (
                kind.get("key", kind.get("keyType")),
                kind.get("value", kind.get("valueType")),
            )
            return f"map<{_type_name(key)}, {_type_name(value)}>"
    return str(kind["type"])


def _inside(kind: Any, path: str) -> Iterator[tuple[str, Fields]]:
    """Find the named fields inside a type, with the path that leads to them."""
    if isinstance(kind, str):
        return
    if "fields" in kind:
        yield path, kind["fields"]
    for part, names in {
        "element": ("element", "elementType"),
        "key": ("key", "keyType"),
        "value": ("value", "valueType"),
    }.items():
        for name in names:
            if name in kind:
                yield from _inside(kind[name], f"{path}.{part}")


def _describe(each: dict[str, Any], prefix: str, parent: Column | None) -> Column:
    metadata = each.get("metadata") or {}
    number = each.get("id", metadata.get("delta.columnMapping.id"))
    default = each.get("write-default", metadata.get("CURRENT_DEFAULT"))
    return Column(
        # Delta's log can have anything here.
        id=number if isinstance(number, int) else None,
        name=each["name"],
        path=f"{prefix}{each['name']}",
        type=_type_name(each["type"]),
        required=each.get("required", not each.get("nullable", True)),
        comment=each.get("doc") or metadata.get("comment"),
        default=None if default is None else str(default),
        parent=parent,
    )


def list_columns(fields: Fields, prefix: str = "", parent: Column | None = None) -> list[Column]:
    """Return every column of a schema, each followed by the fields inside it."""
    found = []
    for each in fields:
        column = _describe(each, prefix, parent)
        found.append(column)
        for path, inner in _inside(each["type"], column.path):
            found.extend(list_columns(inner, f"{path}.", column))
    return found


def _differences(old: Column, new: Column) -> Iterator[Change]:
    if old.name != new.name:
        yield Change("renamed", new.path, old.path, new.path)
    if old.type != new.type:
        yield Change("type", new.path, old.type, new.type)
    if old.required != new.required:
        yield Change("required" if new.required else "optional", new.path)
    if old.comment != new.comment:
        yield Change("comment", new.path, old.comment, new.comment)
    if old.default != new.default:
        yield Change("default", new.path, old.default, new.default)


def _only_in(
    these: dict[Any, Column], others: dict[Any, Column], key: Callable[[Column], Any]
) -> Iterator[Column]:
    """Find the columns that the others don't have. One with all it contains counts once."""
    for name, column in these.items():
        parent = column.parent
        if name not in others and (parent is None or key(parent) in others):
            yield column


def compare(old: Sequence[Column], new: Sequence[Column]) -> list[Change]:
    """Return what changed between two schemas."""
    # Ids are only of use when both have them: column mapping can be turned on later.
    has_ids = all(column.id is not None for column in (*old, *new))

    def key(column: Column) -> Any:
        return column.id if has_ids else column.path

    before, after = ({key(column): column for column in columns} for columns in (old, new))
    changes = [
        Change("added", column.path, after=column.type) for column in _only_in(after, before, key)
    ]
    changes += [
        Change("dropped", column.path, before=column.type)
        for column in _only_in(before, after, key)
    ]
    for name, column in after.items():
        if name in before:
            changes.extend(_differences(before[name], column))
    if [name for name in before if name in after] != [name for name in after if name in before]:
        changes.append(Change("reordered", None))
    return changes


@dataclass(frozen=True)
class Version:
    """A snapshot in the line that leads to the current one."""

    snapshot_id: str
    committed_at: datetime
    # Empty when it isn't known.
    schema_id: int | None
    is_first: bool


@dataclass(frozen=True)
class Step:
    """A point in a table's history where its schema changed."""

    when: When
    # Missing when no version has a known schema.
    snapshot_id: str | None
    committed_at: datetime | None
    columns: list[Column]
    changes: list[Change]


def trace(
    versions: Sequence[Version], schemas: dict[int, Fields], latest: int | None
) -> list[Step]:
    """Follow a table's schema from its oldest version to now.

    Args:
        versions: The line of versions that leads to the current one, oldest first.
        schemas: Every known schema by its number. A number can come back, because Iceberg uses
            the old one again when a change is undone.
        latest: The table's schema now, if the table says so.

    Returns:
        The steps, oldest first. A version with the same schema as the one before it has none.
    """
    steps: list[Step] = []
    number, gap = None, False
    last: Version | None = None
    for version in versions:
        if version.schema_id not in schemas:
            gap = True
            continue
        if version.schema_id != number:
            number = version.schema_id
            columns = list_columns(schemas[number])
            changes = compare(steps[-1].columns, columns) if steps else []
            when: When = "first" if version.is_first else "oldest"
            if steps:
                when = "by" if gap else "in"
            steps.append(Step(when, version.snapshot_id, version.committed_at, columns, changes))
        last, gap = version, False
    if latest in schemas and latest != number:
        columns = list_columns(schemas[latest])
        if last:
            changes = compare(steps[-1].columns, columns)
            steps.append(Step("after", last.snapshot_id, last.committed_at, columns, changes))
        else:
            steps.append(Step("oldest" if versions else "first", None, None, columns, []))
    return steps
