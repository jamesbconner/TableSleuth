"""Request and response models for what can be skipped in a Parquet file."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class SkipRequest(BaseModel):
    """A value to look for in a column. Not for fields inside a column."""

    model_config = ConfigDict(extra="forbid")

    column: Annotated[str, Field(min_length=1, max_length=1000)]
    value: Annotated[str, Field(max_length=200)]


class SkipCheck(BaseModel):
    """How much of a file has to be read to find the rows with a value.

    Each step looks only at what the ones before it left.
    """

    row_groups: int
    rows: int
    by_limits: int = Field(description="Row groups whose smallest and largest value rule it out")
    with_bloom_filter: int = Field(description="Row groups left with a bloom filter to ask")
    by_bloom_filter: int = Field(description="Row groups that the filter rules out")
    with_page_index: int = Field(description="Row groups left with a page index")
    pages: int = Field(description="Pages in those")
    by_page_index: int = Field(description="Pages that the index rules out")
    rows_left: int = Field(description="Rows that have to be read")
