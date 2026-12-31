"""Request and response models for limits."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class LimitInfo(BaseModel):
    """From when on something counts as a problem."""

    name: str
    rule: str = Field(description="The title of the finding that it is for")
    label: str
    unit: Literal["count", "bytes", "percent", "times"] = Field(
        description="A percentage is a part of one, such as 0.25"
    )
    levels: list[Literal["low", "medium", "high"]] = Field(
        description="Which level each number is for. Empty when there is only one number"
    )
    values: list[float]
    defaults: list[float]


Values = Annotated[list[Annotated[float, Field(allow_inf_nan=False)]], Field(max_length=3)]


class LimitChanges(BaseModel):
    """Replaces all limits. Those that are left out get their default back."""

    model_config = ConfigDict(extra="forbid")

    limits: Annotated[dict[str, Values], Field(max_length=100)]
