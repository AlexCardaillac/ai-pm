"""Service tests: the tasks feature's business rules, against real Postgres."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid, NotFound
from app.core.events import Event
from app.features.tasks import service
from app.features.tasks.schemas import (
    ProjectCreate,
    ProjectPatch,
    QuickAddIn,
    TaskCreate,
    TaskOut,
    TaskPatch,
)

TODAY = date(2026, 12, 3)  # a Thursday


async def _events(session: AsyncSession, event_type: str | None = None) -> list[Event]:
    async with session.begin():
        stmt = select(Event).order_by(Event.id)
        if event_type:
            stmt = stmt.where(Event.type == event_type)
        return list(await session.scalars(stmt))


async def _task(session: AsyncSession, title: str = "Task", **fields: Any) -> TaskOut:
    task, _ = await service.create_task(session, TaskCreate(title=title, **fields))
    return task


async def _done(session: AsyncSession, task_id: int) -> TaskOut:
    return await service.update_task(session, task_id, TaskPatch(status="done"))


# --- create and quick add ------------------------------------------------------------------


async def test_create_task_records_task_created(session: AsyncSession) -> None:
    task, created = await service.create_task(
        session, TaskCreate(title="Draft SAS section", project="review", priority="high")
    )

    assert created
    assert (task.title, task.project, task.priority, task.status) == (
        "Draft SAS section",
        "review",
        "high",
        "todo",
    )
    [event] = await _events(session, "task.created")
    assert event.entity_id == str(task.id)
    assert event.payload["title"] == "Draft SAS section"


async def test_same_client_id_twice_creates_one_task(session: AsyncSession) -> None:
    client_id = uuid4()
    first, created_first = await service.create_task(
        session, TaskCreate(title="Once", client_id=client_id)
    )
    second, created_second = await service.create_task(
        session, TaskCreate(title="Replay with other text", client_id=client_id)
    )

    assert (created_first, created_second) == (True, False)
    assert second == first
    assert len(await service.list_tasks(session)) == 1
    assert len(await _events(session, "task.created")) == 1


async def test_quick_add_parses_and_creates_the_project(session: AsyncSession) -> None:
    task, created = await service.quick_add(
        session,
        QuickAddIn(client_id=uuid4(), text="Reply to reviewers #banq !h fri"),
        today=TODAY,
    )

    assert created
    assert (task.title, task.project, task.priority, task.due_date, task.source) == (
        "Reply to reviewers",
        "banq",
        "high",
        date(2026, 12, 4),
        "quick_add",
    )


async def test_quick_add_replay_returns_the_original_task(session: AsyncSession) -> None:
    client_id = uuid4()
    first, _ = await service.quick_add(
        session, QuickAddIn(client_id=client_id, text="Buy milk"), today=TODAY
    )
    again, created = await service.quick_add(
        session, QuickAddIn(client_id=client_id, text="Buy milk"), today=TODAY + timedelta(1)
    )

    assert not created
    assert again == first


async def test_quick_add_reuses_a_project_whatever_its_case(session: AsyncSession) -> None:
    await service.create_project(session, ProjectCreate(name="BANQ"))
    task, _ = await service.quick_add(
        session, QuickAddIn(client_id=uuid4(), text="Read #banq"), today=TODAY
    )

    assert task.project == "BANQ"
    assert len(await service.list_projects(session, today=TODAY)) == 1


async def test_quick_add_with_only_markers_is_invalid(session: AsyncSession) -> None:
    with pytest.raises(Invalid) as info:
        await service.quick_add(
            session, QuickAddIn(client_id=uuid4(), text="#banq !h"), today=TODAY
        )
    assert info.value.code == "empty_title"
    assert await service.list_tasks(session) == []


# --- update, complete, delete --------------------------------------------------------------


async def test_update_records_before_and_after(session: AsyncSession) -> None:
    task = await _task(session, "Rerun fits", priority="low")

    updated = await service.update_task(
        session, task.id, TaskPatch(priority="high", due_date=date(2026, 12, 10))
    )

    assert (updated.priority, updated.due_date) == ("high", date(2026, 12, 10))
    [event] = await _events(session, "task.updated")
    assert event.payload["changes"] == {
        "priority": {"before": "low", "after": "high"},
        "due_date": {"before": None, "after": "2026-12-10"},
    }


async def test_update_without_changes_records_nothing(session: AsyncSession) -> None:
    task = await _task(session, "Same", priority="low")

    await service.update_task(session, task.id, TaskPatch(priority="low"))

    assert await _events(session, "task.updated") == []


async def test_patch_can_clear_and_move_project(session: AsyncSession) -> None:
    task = await _task(session, "Move me", project="a", due_date=date(2026, 12, 5))

    moved = await service.update_task(session, task.id, TaskPatch(project="b"))
    cleared = await service.update_task(session, task.id, TaskPatch(project=None, due_date=None))

    assert moved.project == "b"
    assert (cleared.project, cleared.due_date) == (None, None)


async def test_completing_sets_completed_at_and_reopening_clears_it(
    session: AsyncSession,
) -> None:
    task = await _task(session)

    done = await _done(session, task.id)
    reopened = await service.update_task(session, task.id, TaskPatch(status="todo"))

    assert done.completed_at is not None
    assert reopened.completed_at is None
    assert [e.entity_id for e in await _events(session, "task.completed")] == [str(task.id)]


async def test_missing_task_is_not_found(session: AsyncSession) -> None:
    with pytest.raises(NotFound, match="No task with id 99"):
        await service.update_task(session, 99, TaskPatch(title="x"))


async def test_delete_records_a_snapshot_and_removes_dependencies(session: AsyncSession) -> None:
    fits = await _task(session, "Rerun fits")
    figures = await _task(session, "Update figures")
    await service.add_dependency(session, figures.id, fits.id)

    deleted = await service.delete_task(session, fits.id)

    assert deleted.title == "Rerun fits"
    [event] = await _events(session, "task.deleted")
    assert event.payload["title"] == "Rerun fits"
    assert (await service.get_task(session, figures.id)).depends_on == []
    with pytest.raises(NotFound):
        await service.get_task(session, fits.id)


# --- dependencies --------------------------------------------------------------------------


async def test_dependency_is_listed_and_blocks(session: AsyncSession) -> None:
    fits = await _task(session, "Rerun fits")
    figures = await _task(session, "Update figures")

    updated = await service.add_dependency(session, figures.id, fits.id)

    assert (updated.depends_on, updated.blocked_by) == ([fits.id], [fits.id])
    again = await service.add_dependency(session, figures.id, fits.id)  # idempotent
    assert again.depends_on == [fits.id]


async def test_self_dependency_is_rejected(session: AsyncSession) -> None:
    task = await _task(session)
    with pytest.raises(Invalid) as info:
        await service.add_dependency(session, task.id, task.id)
    assert info.value.code == "self_dependency"


async def test_direct_cycle_is_rejected(session: AsyncSession) -> None:
    a = await _task(session, "A")
    b = await _task(session, "B")
    await service.add_dependency(session, a.id, b.id)

    with pytest.raises(Invalid) as info:
        await service.add_dependency(session, b.id, a.id)
    assert info.value.code == "dependency_cycle"


async def test_indirect_cycle_is_rejected(session: AsyncSession) -> None:
    a, b, c = [await _task(session, t) for t in "ABC"]
    await service.add_dependency(session, a.id, b.id)  # A waits on B
    await service.add_dependency(session, b.id, c.id)  # B waits on C

    with pytest.raises(Invalid) as info:
        await service.add_dependency(session, c.id, a.id)  # C waits on A: cycle
    assert info.value.code == "dependency_cycle"
    assert (await service.get_task(session, c.id)).depends_on == []


async def test_dependency_on_missing_task_is_not_found(session: AsyncSession) -> None:
    task = await _task(session)
    with pytest.raises(NotFound):
        await service.add_dependency(session, task.id, 999)


async def test_remove_dependency(session: AsyncSession) -> None:
    a = await _task(session, "A")
    b = await _task(session, "B")
    await service.add_dependency(session, a.id, b.id)

    assert (await service.remove_dependency(session, a.id, b.id)).depends_on == []
    with pytest.raises(NotFound):
        await service.remove_dependency(session, a.id, b.id)


async def test_completing_the_last_open_dependency_emits_unblocked(
    session: AsyncSession,
) -> None:
    fits = await _task(session, "Rerun fits")
    data = await _task(session, "Get data")
    figures = await _task(session, "Update figures")
    await service.add_dependency(session, figures.id, fits.id)
    await service.add_dependency(session, figures.id, data.id)

    await _done(session, fits.id)
    assert await _events(session, "task.unblocked") == []  # still waits on data

    await _done(session, data.id)
    [event] = await _events(session, "task.unblocked")
    assert event.entity_id == str(figures.id)
    assert event.payload == {
        "task_id": figures.id,
        "title": "Update figures",
        "unblocked_by": data.id,
    }
    assert (await service.get_task(session, figures.id)).blocked_by == []


async def test_no_unblocked_event_for_a_dependent_that_is_already_done(
    session: AsyncSession,
) -> None:
    fits = await _task(session, "Rerun fits")
    figures = await _task(session, "Update figures")
    await service.add_dependency(session, figures.id, fits.id)
    await _done(session, figures.id)

    await _done(session, fits.id)

    assert await _events(session, "task.unblocked") == []


# --- list and search -----------------------------------------------------------------------


async def test_list_filters(session: AsyncSession) -> None:
    await _task(session, "Reply to reviewers", project="banq", due_date=date(2026, 12, 1))
    await _task(session, "Rerun K fits", project="banq", due_date=date(2026, 12, 8))
    await _task(session, "Water plants", notes="the K-shaped one")
    done = await _task(session, "Old thing")
    await _done(session, done.id)

    async def titles(**filters: Any) -> list[str]:
        return [t.title for t in await service.list_tasks(session, **filters)]

    assert await titles(project="BANQ") == ["Reply to reviewers", "Rerun K fits"]
    assert await titles(due_before=date(2026, 12, 3)) == ["Reply to reviewers"]
    assert await titles(status="done") == ["Old thing"]
    assert await titles(q="k") == ["Rerun K fits", "Water plants"]  # title or notes
    assert await titles(q="100%") == []  # wildcards are literal


# --- today view ----------------------------------------------------------------------------


async def test_today_view_puts_each_open_task_in_one_section(session: AsyncSession) -> None:
    yesterday, tomorrow = TODAY - timedelta(1), TODAY + timedelta(1)
    overdue = await _task(session, "Overdue and in progress", due_date=yesterday)
    await service.update_task(session, overdue.id, TaskPatch(status="in_progress"))
    await _task(session, "Due today", due_date=TODAY)
    await _task(session, "Marked blocked", status="blocked")
    dependency = await _task(session, "Dependency", due_date=tomorrow, priority="low")
    waiting = await _task(session, "Waiting on dependency")
    await service.add_dependency(session, waiting.id, dependency.id)
    await _task(session, "In progress", status="in_progress")
    await _task(session, "Later, high", priority="high")
    await _task(session, "Done today", status="done", due_date=TODAY)

    view = await service.today_view(session, today=TODAY)

    def titles(tasks: list[TaskOut]) -> list[str]:
        return [t.title for t in tasks]

    assert view.date == TODAY
    assert titles(view.overdue) == ["Overdue and in progress"]
    assert titles(view.due_today) == ["Due today"]
    assert titles(view.blocked) == ["Marked blocked", "Waiting on dependency"]
    assert titles(view.in_progress) == ["In progress"]
    # Up next: due date first (no date last), then priority.
    assert titles(view.up_next) == ["Dependency", "Later, high"]


async def test_up_next_shows_at_most_ten(session: AsyncSession) -> None:
    for n in range(12):
        await _task(session, f"Task {n}")

    view = await service.today_view(session, today=TODAY)

    assert len(view.up_next) == 10


# --- projects ------------------------------------------------------------------------------


async def test_projects_have_open_and_overdue_counts(session: AsyncSession) -> None:
    await _task(session, "Late", project="banq", due_date=TODAY - timedelta(1))
    await _task(session, "Fine", project="banq", due_date=TODAY)
    finished = await _task(session, "Finished", project="banq", due_date=TODAY - timedelta(1))
    await _done(session, finished.id)
    await service.create_project(session, ProjectCreate(name="empty"))

    projects = {p.name: p for p in await service.list_projects(session, today=TODAY)}

    assert (projects["banq"].open_count, projects["banq"].overdue_count) == (2, 1)
    assert (projects["empty"].open_count, projects["empty"].overdue_count) == (0, 0)


async def test_project_names_are_unique_ignoring_case(session: AsyncSession) -> None:
    await service.create_project(session, ProjectCreate(name="Banq"))
    with pytest.raises(Conflict):
        await service.create_project(session, ProjectCreate(name="banq"))


async def test_archived_projects_are_hidden_by_default(session: AsyncSession) -> None:
    project = await service.create_project(session, ProjectCreate(name="old"))

    archived = await service.update_project(
        session, project.id, ProjectPatch(archived=True), today=TODAY
    )

    assert archived.archived_at is not None
    assert await service.list_projects(session, today=TODAY) == []
    assert len(await service.list_projects(session, today=TODAY, include_archived=True)) == 1


async def test_quick_add_parses_against_the_day_it_was_typed(session: AsyncSession) -> None:
    # Typed offline at 23:50 on Wednesday (Sydney), replayed on Thursday morning.
    typed_at = datetime(2026, 12, 2, 12, 50, tzinfo=UTC)
    task, _ = await service.quick_add(
        session, QuickAddIn(client_id=uuid4(), text="Call Sam tmr", typed_at=typed_at), today=TODAY
    )

    assert task.due_date == date(2026, 12, 3)


@pytest.mark.parametrize(
    ("typed_at", "expected_due"),
    [
        # A phone clock ahead of the server never moves dates later than today's parse.
        (datetime(2026, 12, 6, 0, 0, tzinfo=UTC), date(2026, 12, 4)),
        # Anything older than 30 days parses as if typed 30 days ago.
        (datetime(2026, 6, 1, 0, 0, tzinfo=UTC), date(2026, 11, 4)),
    ],
)
async def test_quick_add_typed_at_is_clamped(
    session: AsyncSession, typed_at: datetime, expected_due: date
) -> None:
    task, _ = await service.quick_add(
        session, QuickAddIn(client_id=uuid4(), text="Ping tmr", typed_at=typed_at), today=TODAY
    )

    assert task.due_date == expected_due


async def test_task_history_is_the_tasks_events_newest_first(session: AsyncSession) -> None:
    task, _ = await service.create_task(session, TaskCreate(title="Tracked"))
    other, _ = await service.create_task(session, TaskCreate(title="Other"))
    await service.update_task(session, task.id, TaskPatch(priority="high"))
    await service.update_task(session, other.id, TaskPatch(priority="low"))

    history = await service.task_history(session, task.id)

    assert [e.type for e in history] == ["task.updated", "task.created"]
    assert history[0].payload["changes"] == {"priority": {"before": "medium", "after": "high"}}


async def test_task_history_of_a_missing_task_is_not_found(session: AsyncSession) -> None:
    with pytest.raises(NotFound):
        await service.task_history(session, 999)


# --- queries for the notification rules ----------------------------------------------------


async def test_open_tasks_due_on_one_day(session: AsyncSession) -> None:
    day = TODAY + timedelta(days=1)
    figures = await _task(session, "Update figures", due_date=day)
    done = await _task(session, "Already done", due_date=day)
    await _done(session, done.id)
    await _task(session, "Later", due_date=day + timedelta(days=1))
    await _task(session, "No date")
    found = await service.open_tasks_due_on(session, day)
    assert [task.id for task in found] == [figures.id]


async def test_due_reminders_are_open_tasks_reminded_inside_the_window(
    session: AsyncSession,
) -> None:
    now = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    due = await _task(session, "Call Sam", remind_at=now - timedelta(minutes=4))
    await _task(session, "Future", remind_at=now + timedelta(minutes=1))
    await _task(session, "Too old", remind_at=now - timedelta(days=2))
    finished = await _task(session, "Finished", remind_at=now - timedelta(minutes=1))
    await _done(session, finished.id)
    await _task(session, "No reminder")
    found = await service.due_reminders(session, now=now, since=now - timedelta(hours=24))
    assert [task.id for task in found] == [due.id]
