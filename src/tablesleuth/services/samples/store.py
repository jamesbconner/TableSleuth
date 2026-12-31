"""Keeps samples for an hour."""

from typing import Final

from tablesleuth.schemas.samples import Sample
from tablesleuth.services import kept

_KIND: Final = "sample"


async def save_sample(task_id: int, sample: Sample) -> None:
    """Keep the rows that a task read."""
    await kept.keep(_KIND, task_id, sample)


async def get_sample(task_id: int) -> Sample | None:
    """Return the rows that a task read, or nothing when they are gone."""
    return await kept.find(_KIND, task_id, Sample)
