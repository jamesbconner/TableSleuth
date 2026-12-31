"""Describes the newer types of Parquet: variants, and shapes on a map."""

import json
import re
from collections.abc import Iterator, Sequence
from typing import Any, Final

import pyarrow.parquet as pq

from tablesleuth.schemas.parquet import ParquetColumn, ParquetShapes, ParquetVariant, VariantField

_GROUP: Final = re.compile(r"\s*(?:required|optional|repeated) group field_id=\S+ (.*) \{")
_VARIANT: Final = re.compile(r"(.*) \(Variant(?:\(\d+\))?\)")
_ANNOTATED: Final = re.compile(r"(.*) \(\w+(?:\(.*\))?\)")

# The numbers that well-known binary has for them. Thousands say which extra dimensions there are.
_SHAPES: Final = {
    1: "point",
    2: "line",
    3: "polygon",
    4: "points",
    5: "lines",
    6: "polygons",
    7: "collection",
}
_DIMENSIONS: Final = {0: "", 1: " Z", 2: " M", 3: " ZM"}


def reference_system(logical: dict[str, Any]) -> str:
    """Return the coordinates' reference system, as a file names it."""
    given = str(logical.get("crs") or "")
    try:
        named = json.loads(given)["name"]
    except ValueError, KeyError, TypeError:
        # A short name such as "srid:4326", or nothing. The format's default is this one.
        return given[:100] or "OGC:CRS84"
    return str(named)[:100]


def _kind(number: int) -> str:
    dimensions, shape = divmod(number, 1000)
    if shape in _SHAPES and dimensions in _DIMENSIONS:
        return f"{_SHAPES[shape]}{_DIMENSIONS[dimensions]}"
    return f"type {number}"


def _range(boxes: Sequence[dict[str, Any]], axis: str) -> tuple[float, float] | None:
    ends = [(box[f"{axis}min"], box[f"{axis}max"]) for box in boxes]
    if not ends or any(low is None or high is None for low, high in ends):
        return None
    # A box can go over the 180th meridian. Then it starts at the larger number, and can't be
    # joined with others this way.
    if len(ends) > 1 and any(low > high for low, high in ends):
        return None
    return min(low for low, _ in ends), max(high for _, high in ends)


def describe_shapes(chunks: Sequence[pq.ColumnChunkMetaData]) -> ParquetShapes | None:
    """Return what is noted about the shapes in a column, or nothing if a part doesn't say."""
    found = []
    for chunk in chunks:
        statistics = chunk.statistics
        if statistics is not None and statistics.has_null_count and not statistics.num_values:
            continue
        if not chunk.is_geo_stats_set or chunk.geo_statistics is None:
            return None
        found.append(chunk.geo_statistics.to_dict())
    # An empty list means that the writer doesn't know.
    kinds = [each["geospatial_types"] or [] for each in found]
    x, y = _range(found, "x"), _range(found, "y")
    if x is None or y is None:
        return None
    return ParquetShapes(
        kinds=sorted({_kind(number) for each in kinds for number in each}) if all(kinds) else [],
        x=x,
        y=y,
        z=_range(found, "z"),
    )


def _variant_paths(schema: pq.ParquetSchema) -> Iterator[str]:
    """Find variants in the written form of the schema. PyArrow has no other way to see them."""
    inside: list[str] = []
    for line in str(schema).splitlines():
        if line.strip() == "}" and inside:
            inside.pop()
        elif group := _GROUP.fullmatch(line):
            variant = _VARIANT.fullmatch(group[1])
            annotated = variant or _ANNOTATED.fullmatch(group[1])
            inside.append(annotated[1] if annotated else group[1])
            if variant:
                # The first one is the file itself.
                yield ".".join(inside[1:])


def _field(parts: Sequence[str]) -> str | None:
    """Return which field of a variant a stored column has, or nothing for one with the rest."""
    name, rest = "", list(parts)
    while rest:
        if rest.pop(0) != "typed_value":
            return None
        if rest[:2] == ["list", "element"]:
            name, rest = f"{name}[]", rest[2:]
        elif rest:
            name = f"{name}.{rest.pop(0)}" if name else rest.pop(0)
    return name


def _filled(column: ParquetColumn) -> int | None:
    return None if column.nulls is None else column.values - column.nulls


def describe_variants(
    schema: pq.ParquetSchema, columns: Sequence[ParquetColumn]
) -> list[ParquetVariant]:
    """Return which fields of variants are stored as columns of their own.

    Args:
        schema: Of the file.
        columns: Every stored column.
    """
    found = []
    for variant in _variant_paths(schema):
        parts = {
            tuple(column.path.removeprefix(f"{variant}.").split(".")): column
            for column in columns
            if column.path.startswith(f"{variant}.")
        }
        # Every variant has this one. Without it, the name was not understood.
        if ("metadata",) not in parts:
            continue
        fields = []
        for path, column in parts.items():
            name = _field(path)
            if name is None:
                continue
            # Next to each column is one for the values that don't fit its type.
            others = parts.get((*path[:-1], "value"))
            fields.append(
                VariantField(
                    name=name,
                    type=column.type,
                    bytes=column.bytes,
                    values=_filled(column),
                    other_values=0 if others is None else _filled(others),
                )
            )
        size = sum(column.bytes for column in parts.values())
        found.append(ParquetVariant(path=variant, bytes=size, fields=fields))
    return found
