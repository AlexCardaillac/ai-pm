"""Request and response models of the chat feature, and the SSE stream's events."""

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints

type Route = Literal["routine", "planning"]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ThreadCreate(_Input):
    title: str | None = Field(default=None, min_length=1, max_length=200)


class ThreadRename(_Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ApprovalAction(BaseModel):
    name: str = Field(description="Tool name, e.g. delete_task")
    args: dict[str, Any]
    description: str = Field(description='One line, e.g. Delete "Make figures" (task 12)')


class PendingApproval(BaseModel):
    actions: list[ApprovalAction]
    requested_at: datetime


class ThreadOut(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    pending_approval: PendingApproval | None
    running: bool = Field(description="An agent run is in progress for this thread")
    titling: bool = Field(description="A title is being generated for this thread")


class MessageIn(_Input):
    text: str = Field(min_length=1, max_length=4000)
    plan: bool = Field(default=False, description="Sent from the Plan chip: use the planning model")


class Decision(_Input):
    type: Literal["approve", "reject"]
    message: str | None = Field(
        default=None, max_length=500, description="For reject: the reason, shown to the agent"
    )


class ResumeIn(_Input):
    decisions: list[Decision] = Field(min_length=1, description="One per pending action, in order")


class ToolTaskRef(BaseModel):
    """The task a tool returned, when its result is one task (added, changed, done...)."""

    id: int
    project: str | None


class ToolCallOut(BaseModel):
    call_id: str
    name: str
    args: dict[str, Any]
    ok: bool | None = Field(description="None while the tool hasn't returned")
    summary: str | None
    task: ToolTaskRef | None = None


class ChatMessageOut(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str
    tools: list[ToolCallOut]


class ThreadMessages(BaseModel):
    thread: ThreadOut
    messages: list[ChatMessageOut]


class ApprovalOut(BaseModel):
    thread_id: UUID
    thread_title: str
    actions: list[ApprovalAction]
    requested_at: datetime


class UsageOut(BaseModel):
    date: date
    runs: int
    model_calls: dict[str, int] = Field(description="Requests per model today")
    input_tokens: int
    output_tokens: int
    planning_model: str
    planning_used: int
    planning_quota: int


# --- SSE events: `event: <name>` and one JSON object on the `data:` line ----------------------


class TokenData(BaseModel):
    text: str


class ToolStartData(BaseModel):
    call_id: str
    name: str
    args: dict[str, Any]


class ToolEndData(BaseModel):
    call_id: str
    name: str
    ok: bool
    summary: str
    task: ToolTaskRef | None = None


class ApprovalRequiredData(BaseModel):
    actions: list[ApprovalAction]


class DoneData(BaseModel):
    pass


class ErrorData(BaseModel):
    code: str
    message: str


class TokenEvent(BaseModel):
    event: Literal["token"] = "token"
    data: TokenData


class ToolStartEvent(BaseModel):
    event: Literal["tool_start"] = "tool_start"
    data: ToolStartData


class ToolEndEvent(BaseModel):
    event: Literal["tool_end"] = "tool_end"
    data: ToolEndData


class ApprovalRequiredEvent(BaseModel):
    event: Literal["approval_required"] = "approval_required"
    data: ApprovalRequiredData


class DoneEvent(BaseModel):
    event: Literal["done"] = "done"
    data: DoneData = Field(default_factory=DoneData)


class ErrorEvent(BaseModel):
    event: Literal["error"] = "error"
    data: ErrorData


type ChatEvent = (
    TokenEvent | ToolStartEvent | ToolEndEvent | ApprovalRequiredEvent | DoneEvent | ErrorEvent
)


class ChatStreamEvent(
    RootModel[
        Annotated[
            TokenEvent
            | ToolStartEvent
            | ToolEndEvent
            | ApprovalRequiredEvent
            | DoneEvent
            | ErrorEvent,
            Field(discriminator="event"),
        ]
    ]
):
    """One event of the chat stream (documents the SSE payloads for the TypeScript types)."""
