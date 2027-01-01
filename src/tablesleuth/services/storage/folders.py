"""Goes through a folder and all folders in it, from the top down."""

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from typing import Final

from tablesleuth.services.storage.paths import LocationError, rules

FOLDERS_AT_ONCE: Final = 16


def is_hidden(name: str) -> bool:
    """Tell whether engines leave this out too.

    Such names are for logs, marks and files that are being written.
    """
    return name.startswith(("_", "."))


def actual_folder(folder: str) -> str | None:
    """Return the place of a local folder without links, or None if it may not be read."""
    try:
        return rules().resolve(folder)
    except LocationError:
        return None


def descend[T](
    level: Iterable[str],
    look: Callable[[str], T],
    take: Callable[[T], list[str]],
    actual: Callable[[str], str | None],
    must_stop: Callable[[], bool],
    seen: Iterable[str] = (),
) -> None:
    """Look at folders, those that are less deep first, and then at the folders in them.

    Args:
        level: The folders to begin with.
        look: Reads a folder. Runs in several threads at once.
        take: Keeps what was read, and returns the folders to look at next.
        actual: Returns what a folder really is, or nothing if it may not be read. A link can lead
            to a folder above it, or out of the allowed ones.
        must_stop: Asked now and then whether to end here.
        seen: Folders that were looked at before.
    """
    known: set[str | None] = {None, *seen}
    with ThreadPoolExecutor(FOLDERS_AT_ONCE, thread_name_prefix="folders") as threads:
        while level:
            deeper: list[str] = []
            # A dictionary, because two links can lead to the same folder.
            new = {place: each for each in level if (place := actual(each)) not in known}
            known.update(new)
            for some in batched(new.values(), FOLDERS_AT_ONCE, strict=False):
                if must_stop():
                    return
                for found in threads.map(look, some):
                    deeper += take(found)
            level = deeper
