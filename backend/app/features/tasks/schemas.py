"""Request and response models for the tasks feature (REST now, MCP tools in M3)."""

from datetime import date, datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

type Status = Literal["todo", "in_progress", "blocked", "done"]
type Priority = Literal["low", "medium", "high"]
type Source = Literal["quick_add", "chat", "api"]


class _Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class TaskOut(BaseModel):
    id: int
    client_id: UUID
    title: str
    notes: str
    project: str | None
    project_id: int | None
    status: Status
    priority: Priority
    due_date: date | None
    remind_at: datetime | None
    source: Source
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    depends_on: list[int] = Field(description="Ids of the tasks this one waits on")
    blocked_by: list[int] = Field(description="The subset of depends_on that is not done yet")


class TaskCreate(_Input):
    title: str = Field(min_length=1, max_length=500)
    notes: str = Field(default="", max_length=20_000)
    project: str | None = Field(default=None, min_length=1, max_length=100)
    status: Status = "todo"
    priority: Priority = "medium"
    due_date: date | None = None
    remind_at: AwareDatetime | None = None
    client_id: UUID | None = Field(
        default=None, description="Client-generated id; repeats are ignored"
    )


class TaskPatch(_Input):
    """Only the fields sent are changed. Send `null` to clear project, due_date or remind_at."""

    title: str | None = Field(default=None, min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=20_000)
    project: str | None = Field(default=None, min_length=1, max_length=100)
    status: Status | None = None
    priority: Priority | None = None
    due_date: date | None = None
    remind_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _required_fields_not_null(self) -> Self:
        for name in ("title", "notes", "status", "priority"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self


class QuickAddIn(_Input):
    client_id: UUID
    text: str = Field(min_length=1, max_length=500)
    typed_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "When the text was typed. Relative dates ('tmr', 'fri') are read from that day, "
            "so an offline add replayed later keeps its meaning. Clamped to the last 30 days."
        ),
    )


class TaskEventOut(BaseModel):
    """One entry of a task's history (an event from the audit log)."""

    id: int
    type: str
    occurred_at: datetime
    payload: dict[str, Any]


class DependencyIn(_Input):
    depends_on_id: int


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    archived_at: datetime | None
    created_at: datetime
    open_count: int
    overdue_count: int


class ProjectCreate(_Input):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5_000)


class ProjectPatch(_Input):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5_000)
    archived: bool | None = None


class TodayView(BaseModel):
    """Each open task appears once, in the first matching section (owner, 2026-12-03)."""

    date: date
    overdue: list[TaskOut]
    due_today: list[TaskOut]
    in_progress: list[TaskOut]
    blocked: list[TaskOut]
    up_next: list[TaskOut]


class ImportCounts(BaseModel):
    projects: int
    tasks: int
    dependencies: int
