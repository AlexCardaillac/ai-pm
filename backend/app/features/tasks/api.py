"""REST adapter for the tasks feature: thin wrappers over tasks.service.

Mounted under /api behind the session cookie (app.main).
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import owner_today
from app.db import get_session
from app.features.tasks import service
from app.features.tasks.schemas import (
    DependencyIn,
    ProjectCreate,
    ProjectOut,
    ProjectPatch,
    QuickAddIn,
    Status,
    TaskCreate,
    TaskEventOut,
    TaskOut,
    TaskPatch,
    TodayView,
)


def owner_date() -> date:
    """The owner's current date; tests override this dependency to fix the clock."""
    return owner_today()


SessionDep = Annotated[AsyncSession, Depends(get_session)]
TodayDep = Annotated[date, Depends(owner_date)]
REPLAYED: dict[int | str, dict[str, Any]] = {
    200: {"model": TaskOut, "description": "client_id seen before: the existing task"}
}

router = APIRouter(tags=["tasks"])


@router.post("/tasks/quick", status_code=201, responses=REPLAYED)
async def quick_add(
    body: QuickAddIn, response: Response, session: SessionDep, today: TodayDep
) -> TaskOut:
    """Quick add: deterministic parser, no LLM. Safe to replay with the same client_id."""
    task, created = await service.quick_add(session, body, today=today)
    if not created:
        response.status_code = 200
    return task


@router.get("/tasks")
async def list_tasks(
    session: SessionDep,
    status: Status | None = None,
    project: str | None = None,
    due_before: date | None = None,
    q: str | None = None,
) -> list[TaskOut]:
    return await service.list_tasks(
        session, status=status, project=project, due_before=due_before, q=q
    )


@router.post("/tasks", status_code=201, responses=REPLAYED)
async def create_task(body: TaskCreate, response: Response, session: SessionDep) -> TaskOut:
    task, created = await service.create_task(session, body)
    if not created:
        response.status_code = 200
    return task


@router.get("/tasks/{task_id}")
async def get_task(task_id: int, session: SessionDep) -> TaskOut:
    return await service.get_task(session, task_id)


@router.get("/tasks/{task_id}/history")
async def task_history(task_id: int, session: SessionDep) -> list[TaskEventOut]:
    """The task's events from the audit log, newest first (at most 100)."""
    return await service.task_history(session, task_id)


@router.patch("/tasks/{task_id}")
async def update_task(task_id: int, body: TaskPatch, session: SessionDep) -> TaskOut:
    return await service.update_task(session, task_id, body)


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: int, session: SessionDep) -> Response:
    await service.delete_task(session, task_id)
    return Response(status_code=204)


@router.post("/tasks/{task_id}/dependencies")
async def add_dependency(task_id: int, body: DependencyIn, session: SessionDep) -> TaskOut:
    """422 with code `dependency_cycle` or `self_dependency` if the dependency is invalid."""
    return await service.add_dependency(session, task_id, body.depends_on_id)


@router.delete("/tasks/{task_id}/dependencies/{depends_on_id}")
async def remove_dependency(task_id: int, depends_on_id: int, session: SessionDep) -> TaskOut:
    return await service.remove_dependency(session, task_id, depends_on_id)


@router.get("/views/today")
async def today_view(session: SessionDep, today: TodayDep) -> TodayView:
    return await service.today_view(session, today=today)


@router.get("/projects")
async def list_projects(
    session: SessionDep, today: TodayDep, include_archived: bool = False
) -> list[ProjectOut]:
    return await service.list_projects(session, today=today, include_archived=include_archived)


@router.post("/projects", status_code=201)
async def create_project(body: ProjectCreate, session: SessionDep) -> ProjectOut:
    return await service.create_project(session, body)


@router.patch("/projects/{project_id}")
async def update_project(
    project_id: int, body: ProjectPatch, session: SessionDep, today: TodayDep
) -> ProjectOut:
    return await service.update_project(session, project_id, body, today=today)
