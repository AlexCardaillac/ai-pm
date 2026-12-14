"""MCP server for the tasks feature (the tutorial's servers/tasks_server.py, plus planning tools).

Mounted at /mcp/tasks/ behind the MCP bearer token (app.core.mcp). Each tool is a thin
adapter over tasks.service or tasks.ranking. Docstrings are written for the model: they
are the tool descriptions it reads.
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import owner_today
from app.core.errors import AppError
from app.db import get_sessionmaker
from app.features.tasks import ranking, service
from app.features.tasks.schemas import Priority, Status, TaskCreate, TaskOut, TaskPatch

mcp = FastMCP(
    "tasks",
    instructions="The owner's task database: tasks, projects, dependencies and planning tools.",
)

READ_ONLY = {"readOnlyHint": True}
IsoDate = Annotated[date, Field(description="ISO date, YYYY-MM-DD")]
Title = Annotated[
    str,
    Field(
        description="What to do, in a few words (at most about 8), starting with a verb, "
        'e.g. "Book the dentist". No dates, reasons or details: those go in notes.'
    ),
]
Notes = Annotated[
    str,
    Field(
        description="Everything else the owner said about the task: context, reasons, "
        "details, names, numbers, links. Keep their facts and wording; add nothing. Empty "
        "when the title says it all."
    ),
]


def today() -> date:
    """The owner's date. Tests and evals patch this to fix the clock."""
    return owner_today()


class ToolTask(BaseModel):
    """A task as the model sees it: no client ids or timestamps, to save tokens."""

    id: int
    title: str
    project: str | None
    status: Status
    priority: Priority
    due_date: date | None
    notes: str
    depends_on: list[int]
    blocked_by: list[int] = Field(description="Open tasks it still waits on")


class TodaySummary(BaseModel):
    date: date
    overdue: list[ToolTask]
    due_today: list[ToolTask]
    in_progress: list[ToolTask]
    blocked: list[ToolTask]
    up_next: list[ToolTask]


def _brief(task: TaskOut) -> ToolTask:
    return ToolTask.model_validate(task.model_dump(include=set(ToolTask.model_fields)))


@asynccontextmanager
async def _session() -> AsyncIterator[AsyncSession]:
    """A session for one tool call; service errors reach the model as a readable message."""
    try:
        async with get_sessionmaker()() as session:
            yield session
    except AppError as exc:
        raise ToolError(exc.message) from exc
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ToolError(f"Invalid arguments: {problems}") from exc


@mcp.tool
async def add_task(
    title: Title,
    project: str | None = None,
    priority: Priority = "medium",
    due_date: IsoDate | None = None,
    notes: Notes = "",
) -> ToolTask:
    """Create a task. The project is created if it doesn't exist. Split the owner's words:
    a short title saying what to do, and the details in notes."""
    async with _session() as session:
        data = TaskCreate(
            title=title, project=project, priority=priority, due_date=due_date, notes=notes
        )
        task, _ = await service.create_task(session, data, source="chat")
        return _brief(task)


@mcp.tool(annotations=READ_ONLY)
async def list_tasks(
    status: Status | None = None,
    project: str | None = None,
    due_before: IsoDate | None = None,
    query: str | None = None,
) -> list[ToolTask]:
    """List tasks, optionally filtered by status, project, due date (on or before) or a
    text search in title and notes. Use it to find a task's id before changing it."""
    async with _session() as session:
        tasks = await service.list_tasks(
            session, status=status, project=project, due_before=due_before, q=query
        )
        return [_brief(t) for t in tasks]


@mcp.tool
async def update_task(
    task_id: int,
    status: Status | None = None,
    priority: Priority | None = None,
    due_date: IsoDate | None = None,
    notes: Annotated[
        str | None,
        Field(
            description="Replaces the whole notes text: to add to it, send the current notes "
            "with the new details appended."
        ),
    ] = None,
    title: Annotated[
        str | None, Field(description="What to do, in a few words. Details go in notes.")
    ] = None,
    project: str | None = None,
) -> ToolTask:
    """Change fields of an existing task, e.g. mark it done. Fields left out stay as they are."""
    fields = {
        "status": status,
        "priority": priority,
        "due_date": due_date,
        "notes": notes,
        "title": title,
        "project": project,
    }
    async with _session() as session:
        patch = TaskPatch.model_validate({k: v for k, v in fields.items() if v is not None})
        return _brief(await service.update_task(session, task_id, patch))


@mcp.tool(annotations={"destructiveHint": True})
async def delete_task(task_id: int) -> ToolTask:
    """Permanently delete a task. The owner must approve this first."""
    async with _session() as session:
        return _brief(await service.delete_task(session, task_id))


@mcp.tool
async def add_dependency(task_id: int, depends_on_id: int) -> ToolTask:
    """Record that task_id cannot start until depends_on_id is done."""
    async with _session() as session:
        return _brief(await service.add_dependency(session, task_id, depends_on_id))


@mcp.tool(annotations=READ_ONLY)
async def overdue_tasks() -> list[ToolTask]:
    """List unfinished tasks whose due date has passed."""
    async with _session() as session:
        tasks = await service.list_tasks(session, due_before=today() - timedelta(days=1))
        return [_brief(t) for t in tasks if t.status != "done"]


@mcp.tool(annotations=READ_ONLY)
async def blocked_tasks() -> list[ToolTask]:
    """List unfinished tasks that wait on other unfinished tasks (see blocked_by)."""
    async with _session() as session:
        tasks = await service.list_tasks(session)
        return [_brief(t) for t in tasks if t.status != "done" and t.blocked_by]


@mcp.tool(annotations=READ_ONLY)
async def suggest_next_tasks(limit: int = 5) -> list[ranking.RankedTask]:
    """What to work on next: open tasks that can start now, best first, each with a reason.
    The ranking weighs overdue days, due dates, priority, how many tasks finishing it
    unblocks, and work already in progress. Use it instead of ranking tasks yourself."""
    async with _session() as session:
        tasks = await service.list_tasks(session)
    return ranking.suggest_next_tasks(tasks, today=today(), limit=limit)


@mcp.tool(annotations=READ_ONLY)
async def dependency_order(project: str | None = None) -> ranking.DependencyOrder:
    """Open tasks in an order that respects their dependencies, grouped in steps
    (step 1 can start now). Reports tasks stuck in a dependency cycle. Use it instead of
    working out the order yourself."""
    async with _session() as session:
        tasks = await service.list_tasks(session)
    return ranking.dependency_order(tasks, project=project)


@mcp.tool(annotations=READ_ONLY)
async def today_summary() -> TodaySummary:
    """Today's view in one call: overdue, due today, in progress, blocked and up next."""
    async with _session() as session:
        view = await service.today_view(session, today=today())
    return TodaySummary(
        date=view.date,
        overdue=[_brief(t) for t in view.overdue],
        due_today=[_brief(t) for t in view.due_today],
        in_progress=[_brief(t) for t in view.in_progress],
        blocked=[_brief(t) for t in view.blocked],
        up_next=[_brief(t) for t in view.up_next],
    )


async def describe_action(name: str, args: Mapping[str, Any]) -> str | None:
    """The approval card's line for a gated tool, e.g. 'Delete "Make figures" (task 12)'."""
    if name != "delete_task":
        return None
    task_id = int(args["task_id"])
    async with get_sessionmaker()() as session:
        task = await service.get_task(session, task_id)
    return f'Delete "{task.title}" (task {task_id})'
