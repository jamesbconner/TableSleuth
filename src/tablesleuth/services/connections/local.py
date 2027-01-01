"""Checks whether the local folders with tables can be read."""

from pathlib import Path
from typing import Final

from tablesleuth.schemas.connections import LocalStatus
from tablesleuth.services.connections.errors import ConnectionFailedError
from tablesleuth.services.connections.run import call
from tablesleuth.services.storage import rules
from tablesleuth.services.storage.folders import is_hidden

MISSING: Final = (
    "A folder with local tables doesn't exist. LOCAL_TABLES_DIR and PATH_MAPPING set them"
)
UNREADABLE: Final = "A folder with local tables can't be read"


def _has_something(folder: str) -> bool:
    try:
        return any(not is_hidden(each.name) for each in Path(folder).iterdir())
    except FileNotFoundError:
        raise ConnectionFailedError(MISSING) from None
    except OSError:
        raise ConnectionFailedError(UNREADABLE) from None


def _look() -> bool:
    # All of them, because each one can be the one with the problem.
    used = [_has_something(folder) for folder in rules().actual_folders]
    return any(used)


async def check_local() -> LocalStatus:
    """Report whether there is something in the local folders. They exist before they are used."""
    try:
        return LocalStatus(state="ok" if await call("Local folders", _look) else "not_set_up")
    except ConnectionFailedError as exc:
        return LocalStatus(state="failed", error=str(exc))
