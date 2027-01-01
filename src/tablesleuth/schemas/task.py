"""Response models for background tasks."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from tablesleuth.db import TaskStatus

LogLevel = Literal["info", "warning", "error"]


class TaskEvent(BaseModel):
    """One line of a task's log."""

    time: datetime
    level: LogLevel
    message: str


class TaskSummary(BaseModel):
    """A task as shown in a list."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    task_type: str
    table_id: int | None
    table_name: str | None
    arguments: dict[str, str]
    status: TaskStatus
    progress_current: int
    progress_total: int
    progress_message: str | None
    result_summary: dict[str, Any] | None
    created_at: datetime
    completed_at: datetime | None


class TaskPage(BaseModel):
    """A part of the tasks that were asked for, newest first."""

    model_config = ConfigDict(from_attributes=True)

    total: int = Field(description="How many there are on all pages")
    tasks: list[TaskSummary]


class TaskDetail(TaskSummary):
    """A task with its log."""

    event_log: list[TaskEvent]
