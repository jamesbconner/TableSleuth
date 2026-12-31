"""What can be done with DuckDB's types."""

import re
from typing import Final

WHOLE: Final = re.compile(r"U?(TINY|SMALL|BIG|HUGE)INT|U?INTEGER")
NUMBER: Final = re.compile(rf"{WHOLE.pattern}|FLOAT|DOUBLE|DECIMAL\(\d+,\d+\)")
TIME: Final = re.compile(r"DATE|TIMESTAMP(_S|_MS|_NS| WITH TIME ZONE| WITHOUT TIME ZONE)?")
_OTHER: Final = re.compile(
    r"VARCHAR|BOOLEAN|UUID|BLOB|TIME( WITH TIME ZONE)?|ENUM\(.*\)", re.DOTALL
)


def is_simple(kind: str) -> bool:
    """Return whether values of a type can be compared, and have no others inside."""
    return any(each.fullmatch(kind) for each in (NUMBER, TIME, _OTHER))
