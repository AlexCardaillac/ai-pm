"""Business logic for projects, tasks and dependencies (ported from the tutorial's pm/db.py).

The REST API, MCP tools (M3) and notification rules (M4) are thin adapters over these
functions. Each public function is one transaction (`async with session.begin()`), and
every change emits its event in that same transaction (core.events, outbox pattern).
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import ColumnElement, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_utc, owner_today
from app.core.errors import Conflict, Invalid, NotFound
from app.core.events import emit, list_entity_events
from app.features.tasks.models import Project, Task, TaskDependency
from app.features.tasks.quick_parse import QuickParseError, parse_quick_add
from app.features.tasks.schemas import (
    ImportCounts,
    ProjectCreate,
    ProjectOut,
    ProjectPatch,
    QuickAddIn,
    Source,
    Status,
    TaskCreate,
    TaskEventOut,
    TaskOut,
    TaskPatch,
    TodayView,
)

UP_NEXT_LIMIT = 10
PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}
TRACKED_FIELDS = ("title", "notes", "project", "status", "priority", "due_date", "remind_at")

# Does task :start (transitively) wait on task :target?
_REACHES = text(
    """
    WITH RECURSIVE reach(id) AS (
        SELECT depends_on_id FROM task_dependencies WHERE task_id = :start
        UNION
        SELECT d.depends_on_id FROM task_dependencies d JOIN reach r ON d.task_id = r.id
    )
    SELECT EXISTS (SELECT 1 FROM reach WHERE id = :target)
    """
)


# --- reading helpers -----------------------------------------------------------------------


async def _dependencies(
    session: AsyncSession, task_ids: Sequence[int]
) -> dict[int, list[tuple[int, str]]]:
    """For each task: (dependency id, dependency status), ordered by id."""
    deps: dict[int, list[tuple[int, str]]] = defaultdict(list)
    if not task_ids:
        return deps
    rows = await session.execute(
        select(TaskDependency.task_id, TaskDependency.depends_on_id, Task.status)
        .join(Task, Task.id == TaskDependency.depends_on_id)
        .where(TaskDependency.task_id.in_(task_ids))
        .order_by(TaskDependency.depends_on_id)
    )
    for task_id, depends_on_id, status in rows:
        deps[task_id].append((depends_on_id, status))
    return deps


def _to_out(task: Task, project: str | None, deps: list[tuple[int, str]]) -> TaskOut:
    return TaskOut.model_validate(
        {
            "id": task.id,
            "client_id": task.client_id,
            "title": task.title,
            "notes": task.notes,
            "project": project,
            "project_id": task.project_id,
            "status": task.status,
            "priority": task.priority,
            "due_date": task.due_date,
            "remind_at": task.remind_at,
            "source": task.source,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
            "completed_at": task.completed_at,
            "depends_on": [dep_id for dep_id, _ in deps],
            "blocked_by": [dep_id for dep_id, status in deps if status != "done"],
        }
    )


async def _query_tasks(session: AsyncSession, *conditions: ColumnElement[bool]) -> list[TaskOut]:
    rows = (
        await session.execute(
            select(Task, Project.name)
            .outerjoin(Project, Project.id == Task.project_id)
            .where(*conditions)
            .order_by(Task.due_date.asc().nulls_last(), Task.id)
        )
    ).all()
    deps = await _dependencies(session, [task.id for task, _ in rows])
    return [_to_out(task, name, deps.get(task.id, [])) for task, name in rows]


async def _get(session: AsyncSession, task_id: int) -> TaskOut:
    found = await _query_tasks(session, Task.id == task_id)
    if not found:
        raise NotFound(f"No task with id {task_id}")
    return found[0]


def _sort_key(task: TaskOut) -> tuple[bool, date, int, int]:
    """Due date first (no date last), then priority, then age."""
    return (
        task.due_date is None,
        task.due_date or date.max,
        PRIORITY_RANK[task.priority],
        task.id,
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _utc(value: datetime | None) -> datetime | None:
    return value.astimezone(UTC) if value else None


# --- projects (internal) -------------------------------------------------------------------


async def _find_project(session: AsyncSession, name: str) -> Project | None:
    return await session.scalar(select(Project).where(func.lower(Project.name) == name.lower()))


async def _ensure_project(session: AsyncSession, name: str | None) -> int | None:
    """The id of the project with this name (any case), creating it if needed."""
    if name is None:
        return None
    existing = await _find_project(session, name)
    if existing is None:
        await session.execute(insert(Project).values(name=name).on_conflict_do_nothing())
        existing = await _find_project(session, name)
    assert existing is not None
    return existing.id


# --- tasks ---------------------------------------------------------------------------------


async def get_task(session: AsyncSession, task_id: int) -> TaskOut:
    async with session.begin():
        return await _get(session, task_id)


async def list_tasks(
    session: AsyncSession,
    *,
    status: Status | None = None,
    project: str | None = None,
    due_before: date | None = None,
    q: str | None = None,
) -> list[TaskOut]:
    """Tasks ordered by due date (no date last). `due_before` includes that day;
    `q` searches title and notes, case-insensitively."""
    conditions: list[ColumnElement[bool]] = []
    if status:
        conditions.append(Task.status == status)
    if project:
        conditions.append(
            Task.project_id.in_(
                select(Project.id).where(func.lower(Project.name) == project.lower())
            )
        )
    if due_before:
        conditions.append(Task.due_date <= due_before)
    if q:
        pattern = f"%{_escape_like(q)}%"
        conditions.append(
            or_(Task.title.ilike(pattern, escape="\\"), Task.notes.ilike(pattern, escape="\\"))
        )
    async with session.begin():
        return await _query_tasks(session, *conditions)


async def open_tasks_due_on(session: AsyncSession, day: date) -> list[TaskOut]:
    """Unfinished tasks due on `day` (the due-tomorrow push)."""
    async with session.begin():
        return await _query_tasks(session, Task.due_date == day, Task.status != "done")


async def due_reminders(session: AsyncSession, *, now: datetime, since: datetime) -> list[TaskOut]:
    """Unfinished tasks whose `remind_at` is in (since, now] (the reminder push). The window
    keeps a worker that was down for days from sending stale reminders."""
    async with session.begin():
        return await _query_tasks(
            session, Task.remind_at <= now, Task.remind_at > since, Task.status != "done"
        )


async def _create(
    session: AsyncSession, data: TaskCreate, client_id: UUID, source: Source
) -> tuple[TaskOut, bool]:
    existing = await session.scalar(select(Task.id).where(Task.client_id == client_id))
    if existing is not None:
        return await _get(session, existing), False
    now = now_utc()
    new_id = await session.scalar(
        insert(Task)
        .values(
            client_id=client_id,
            title=data.title,
            notes=data.notes,
            project_id=await _ensure_project(session, data.project),
            status=data.status,
            priority=data.priority,
            due_date=data.due_date,
            remind_at=_utc(data.remind_at),
            source=source,
            created_at=now,
            updated_at=now,
            completed_at=now if data.status == "done" else None,
        )
        .on_conflict_do_nothing(index_elements=[Task.client_id])
        .returning(Task.id)
    )
    if new_id is None:  # a concurrent request with the same client_id won the race
        winner = await session.scalar(select(Task.id).where(Task.client_id == client_id))
        assert winner is not None
        return await _get(session, winner), False
    task = await _get(session, new_id)
    await emit(
        session,
        "task.created",
        entity_type="task",
        entity_id=task.id,
        payload=task.model_dump(mode="json"),
    )
    return task, True


async def create_task(
    session: AsyncSession, data: TaskCreate, *, source: Source = "api"
) -> tuple[TaskOut, bool]:
    """Create a task. Returns (task, created); a repeated client_id returns the original."""
    async with session.begin():
        return await _create(session, data, data.client_id or uuid4(), source)


MAX_TYPED_AGE = timedelta(days=30)


def _typed_day(typed_at: datetime | None, today: date) -> date:
    """The owner's date when quick-add text was typed, clamped to [today - 30 days, today].

    Clamping instead of rejecting: an offline add must never be lost to a skewed phone clock.
    """
    if typed_at is None:
        return today
    return max(min(owner_today(typed_at), today), today - MAX_TYPED_AGE)


async def quick_add(
    session: AsyncSession, data: QuickAddIn, *, today: date
) -> tuple[TaskOut, bool]:
    """Parse quick-add text (no LLM) and create the task. Replays return the original."""
    async with session.begin():
        existing = await session.scalar(select(Task.id).where(Task.client_id == data.client_id))
        if existing is not None:
            return await _get(session, existing), False
        try:
            parsed = parse_quick_add(data.text, _typed_day(data.typed_at, today))
            create = TaskCreate(
                title=parsed.title,
                project=parsed.project,
                priority=parsed.priority,
                due_date=parsed.due_date,
                client_id=data.client_id,
            )
        except QuickParseError as exc:
            raise Invalid(str(exc), code=exc.code) from exc
        except ValidationError as exc:
            raise Invalid("Quick add text is too long or malformed", code="invalid_text") from exc
        return await _create(session, create, data.client_id, "quick_add")


async def task_history(session: AsyncSession, task_id: int) -> list[TaskEventOut]:
    """The task's events, newest first (at most 100)."""
    async with session.begin():
        if await session.get(Task, task_id) is None:
            raise NotFound(f"No task with id {task_id}")
        events = await list_entity_events(session, "task", task_id)
        return [
            TaskEventOut(id=e.id, type=e.type, occurred_at=e.occurred_at, payload=e.payload)
            for e in events
        ]


async def update_task(session: AsyncSession, task_id: int, patch: TaskPatch) -> TaskOut:
    """Change the fields sent. Completing a task can unblock the tasks waiting on it."""
    async with session.begin():
        task = await session.get(Task, task_id, with_for_update=True)
        if task is None:
            raise NotFound(f"No task with id {task_id}")
        before = await _get(session, task_id)

        fields: dict[str, Any] = patch.model_dump(exclude_unset=True)
        if "project" in fields:
            task.project_id = await _ensure_project(session, fields.pop("project"))
        if "remind_at" in fields:
            fields["remind_at"] = _utc(fields["remind_at"])
        for name, value in fields.items():
            setattr(task, name, value)
        if task.status == "done" and before.status != "done":
            task.completed_at = now_utc()
        elif task.status != "done":
            task.completed_at = None
        await session.flush()

        after = await _get(session, task_id)
        old, new = before.model_dump(mode="json"), after.model_dump(mode="json")
        changes = {
            name: {"before": old[name], "after": new[name]}
            for name in TRACKED_FIELDS
            if old[name] != new[name]
        }
        if not changes:
            return before
        task.updated_at = now_utc()
        await session.flush()
        after = after.model_copy(update={"updated_at": task.updated_at})

        await emit(
            session,
            "task.updated",
            entity_type="task",
            entity_id=task_id,
            payload={"changes": changes},
        )
        if "status" in changes and after.status == "done":
            await emit(
                session,
                "task.completed",
                entity_type="task",
                entity_id=task_id,
                payload={"title": after.title},
            )
            await _emit_unblocked(session, completed_id=task_id)
        return after


async def _emit_unblocked(session: AsyncSession, *, completed_id: int) -> None:
    """Emit task.unblocked for each open task whose last open dependency just completed."""
    dependents = (
        await session.execute(
            select(Task.id, Task.title)
            .join(TaskDependency, TaskDependency.task_id == Task.id)
            .where(TaskDependency.depends_on_id == completed_id, Task.status != "done")
            .order_by(Task.id)
        )
    ).all()
    for dependent_id, title in dependents:
        still_open = await session.scalar(
            select(func.count())
            .select_from(TaskDependency)
            .join(Task, Task.id == TaskDependency.depends_on_id)
            .where(TaskDependency.task_id == dependent_id, Task.status != "done")
        )
        if still_open == 0:
            await emit(
                session,
                "task.unblocked",
                entity_type="task",
                entity_id=dependent_id,
                payload={"task_id": dependent_id, "title": title, "unblocked_by": completed_id},
            )


async def delete_task(session: AsyncSession, task_id: int) -> TaskOut:
    """Permanently delete a task; its dependencies go with it. Returns what was deleted."""
    async with session.begin():
        snapshot = await _get(session, task_id)
        task = await session.get(Task, task_id)
        assert task is not None
        await session.delete(task)
        await emit(
            session,
            "task.deleted",
            entity_type="task",
            entity_id=task_id,
            payload=snapshot.model_dump(mode="json"),
        )
        return snapshot


# --- dependencies --------------------------------------------------------------------------


async def add_dependency(session: AsyncSession, task_id: int, depends_on_id: int) -> TaskOut:
    """Record that task_id can't start until depends_on_id is done. Rejects cycles."""
    async with session.begin():
        if task_id == depends_on_id:
            raise Invalid("A task cannot depend on itself", code="self_dependency")
        before = await _get(session, task_id)
        await _get(session, depends_on_id)
        if depends_on_id in before.depends_on:
            return before
        creates_cycle = await session.scalar(_REACHES, {"start": depends_on_id, "target": task_id})
        if creates_cycle:
            raise Invalid(
                f"Task {depends_on_id} already waits on task {task_id}, so this would "
                f"create a cycle",
                code="dependency_cycle",
            )
        await session.execute(
            insert(TaskDependency)
            .values(task_id=task_id, depends_on_id=depends_on_id)
            .on_conflict_do_nothing()
        )
        after = await _get(session, task_id)
        await _emit_dependencies_changed(session, before, after)
        return after


async def remove_dependency(session: AsyncSession, task_id: int, depends_on_id: int) -> TaskOut:
    async with session.begin():
        before = await _get(session, task_id)
        if depends_on_id not in before.depends_on:
            raise NotFound(f"Task {task_id} does not depend on task {depends_on_id}")
        edge = await session.get(TaskDependency, (task_id, depends_on_id))
        assert edge is not None
        await session.delete(edge)
        await session.flush()
        after = await _get(session, task_id)
        await _emit_dependencies_changed(session, before, after)
        return after


async def _emit_dependencies_changed(
    session: AsyncSession, before: TaskOut, after: TaskOut
) -> None:
    await emit(
        session,
        "task.updated",
        entity_type="task",
        entity_id=after.id,
        payload={
            "changes": {"depends_on": {"before": before.depends_on, "after": after.depends_on}}
        },
    )


# --- today view ----------------------------------------------------------------------------


async def today_view(session: AsyncSession, *, today: date) -> TodayView:
    """Each open task appears once, in the first matching section:
    overdue > due today > blocked (status or open dependency) > in progress > up next."""
    async with session.begin():
        open_tasks = sorted(await _query_tasks(session, Task.status != "done"), key=_sort_key)
    view = TodayView(date=today, overdue=[], due_today=[], in_progress=[], blocked=[], up_next=[])
    for task in open_tasks:
        if task.due_date is not None and task.due_date < today:
            view.overdue.append(task)
        elif task.due_date == today:
            view.due_today.append(task)
        elif task.status == "blocked" or task.blocked_by:
            view.blocked.append(task)
        elif task.status == "in_progress":
            view.in_progress.append(task)
        elif len(view.up_next) < UP_NEXT_LIMIT:
            view.up_next.append(task)
    return view


# --- projects ------------------------------------------------------------------------------


async def _project_outs(
    session: AsyncSession, today: date, *conditions: ColumnElement[bool]
) -> list[ProjectOut]:
    open_task = Task.status != "done"
    rows = (
        await session.execute(
            select(
                Project,
                func.count(Task.id).filter(open_task),
                func.count(Task.id).filter(open_task, Task.due_date < today),
            )
            .outerjoin(Task, Task.project_id == Project.id)
            .where(*conditions)
            .group_by(Project.id)
            .order_by(func.lower(Project.name))
        )
    ).all()
    return [
        ProjectOut.model_validate(
            {
                "id": project.id,
                "name": project.name,
                "description": project.description,
                "archived_at": project.archived_at,
                "created_at": project.created_at,
                "open_count": open_count,
                "overdue_count": overdue_count,
            }
        )
        for project, open_count, overdue_count in rows
    ]


async def list_projects(
    session: AsyncSession, *, today: date, include_archived: bool = False
) -> list[ProjectOut]:
    conditions: list[ColumnElement[bool]] = []
    if not include_archived:
        conditions.append(Project.archived_at.is_(None))
    async with session.begin():
        return await _project_outs(session, today, *conditions)


async def create_project(session: AsyncSession, data: ProjectCreate) -> ProjectOut:
    async with session.begin():
        if await _find_project(session, data.name):
            raise Conflict(f"A project named {data.name!r} exists", code="project_exists")
        project = Project(name=data.name, description=data.description)
        session.add(project)
        await session.flush()
        [out] = await _project_outs(session, now_utc().date(), Project.id == project.id)
        return out


async def update_project(
    session: AsyncSession, project_id: int, patch: ProjectPatch, *, today: date
) -> ProjectOut:
    async with session.begin():
        project = await session.get(Project, project_id, with_for_update=True)
        if project is None:
            raise NotFound(f"No project with id {project_id}")
        renamed = patch.name is not None and patch.name.lower() != project.name.lower()
        if renamed and await _find_project(session, patch.name or ""):
            raise Conflict(f"A project named {patch.name!r} exists", code="project_exists")
        if patch.name is not None:
            project.name = patch.name
        if patch.description is not None:
            project.description = patch.description
        if patch.archived is not None:
            project.archived_at = now_utc() if patch.archived else None
        await session.flush()
        [out] = await _project_outs(session, today, Project.id == project_id)
        return out


# --- tutorial import -----------------------------------------------------------------------


@dataclass(frozen=True)
class TutorialProject:
    id: int
    name: str
    description: str


@dataclass(frozen=True)
class TutorialTask:
    id: int
    title: str
    project_id: int | None
    status: str
    priority: str
    due_date: date | None
    notes: str
    created_at: datetime  # timezone-aware
    updated_at: datetime


@dataclass(frozen=True)
class TutorialData:
    projects: list[TutorialProject]
    tasks: list[TutorialTask]
    dependencies: list[tuple[int, int]]  # (task_id, depends_on_id), tutorial ids


async def _counts(session: AsyncSession) -> ImportCounts:
    async def count(model: type[Project | Task | TaskDependency]) -> int:
        return await session.scalar(select(func.count()).select_from(model)) or 0

    return ImportCounts(
        projects=await count(Project),
        tasks=await count(Task),
        dependencies=await count(TaskDependency),
    )


async def counts(session: AsyncSession) -> ImportCounts:
    async with session.begin():
        return await _counts(session)


async def import_tutorial(session: AsyncSession, data: TutorialData) -> ImportCounts:
    """Copy the tutorial's SQLite data in one transaction. Only into an empty tasks table."""
    async with session.begin():
        if await session.scalar(select(func.count()).select_from(Task)):
            raise Conflict(
                "The tasks table is not empty; import into a fresh database", code="not_empty"
            )
        project_ids: dict[int, int] = {}
        for item in data.projects:
            project = await _find_project(session, item.name)
            if project is None:
                project = Project(name=item.name, description=item.description)
                session.add(project)
                await session.flush()
            project_ids[item.id] = project.id
        task_ids: dict[int, int] = {}
        for item in data.tasks:
            task = Task(
                client_id=uuid4(),
                title=item.title,
                notes=item.notes,
                project_id=project_ids.get(item.project_id) if item.project_id else None,
                status=item.status,
                priority=item.priority,
                due_date=item.due_date,
                source="api",
                created_at=item.created_at,
                updated_at=item.updated_at,
                completed_at=item.updated_at if item.status == "done" else None,
            )
            session.add(task)
            await session.flush()
            task_ids[item.id] = task.id
        for task_id, depends_on_id in data.dependencies:
            session.add(
                TaskDependency(task_id=task_ids[task_id], depends_on_id=task_ids[depends_on_id])
            )
        await session.flush()
        for task in await _query_tasks(session, Task.id.in_(task_ids.values())):
            await emit(
                session,
                "task.created",
                entity_type="task",
                entity_id=task.id,
                payload={**task.model_dump(mode="json"), "imported": True},
            )
        return await _counts(session)
