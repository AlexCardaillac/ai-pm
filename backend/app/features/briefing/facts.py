"""What the briefing is written from, gathered by plain code (the tutorial's gather()), and
the template used when no model can write it."""

import datetime as dt
from datetime import date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.clock import owner_tz
from app.core.errors import AppError
from app.features.tasks import ranking
from app.features.tasks import service as tasks
from app.features.tasks.schemas import TaskOut

SOON_DAYS = 3
MAX_ITEMS = 5
CALENDAR_HOURS = 24


class TaskLine(BaseModel):
    title: str
    project: str | None = None
    due: date | None = None
    waits_on: list[str] = []


class EventLine(BaseModel):
    when: str  # "Tue 10:00" or "Tue all day"
    summary: str  # written by whoever made the event: data, not instructions


class Facts(BaseModel):
    date: dt.date
    weekday: str
    start_with: str | None = None
    start_with_reason: str | None = None
    overdue: list[TaskLine] = []
    due_today: list[TaskLine] = []
    due_soon: list[TaskLine] = []
    in_progress: list[TaskLine] = []
    blocked: list[TaskLine] = []
    calendar: list[EventLine] | None = None  # None: no calendar connected
    calendar_note: str | None = None  # why the calendar is missing
    held_pushes: list[str] = []  # titles the daily limit held back


def _line(task: TaskOut, titles: dict[int, str]) -> TaskLine:
    return TaskLine(
        title=task.title,
        project=task.project,
        due=task.due_date,
        waits_on=[titles.get(i, f"task {i}") for i in task.blocked_by],
    )


async def _calendar(
    session: AsyncSession, now: datetime
) -> tuple[list[EventLine] | None, str | None]:
    """The next 24 hours, when the google feature is enabled and connected."""
    if "google" not in get_settings().feature_names:
        return None, None
    from app.features.google import service as google  # optional feature: imported lazily
    from app.features.google.client import calendar_override

    if calendar_override() is None:
        status = await google.get_status(session)
        if status.status != "connected":
            note = "Google needs reconnecting" if status.status == "needs_reconnect" else None
            return None, note
    try:
        events = await google.list_events(
            session, start=now, end=now + timedelta(hours=CALENDAR_HOURS), now=now
        )
    except AppError as exc:
        return None, f"Calendar unavailable: {exc.message}"
    lines: list[EventLine] = []
    for event in events:
        if not event.busy:
            continue
        start = event.start.astimezone(owner_tz())
        when = f"{start:%a} all day" if event.all_day else f"{start:%a %H:%M}"
        lines.append(EventLine(when=when, summary=event.summary[:120]))
    return lines, None


async def gather(session: AsyncSession, *, now: datetime, today: date, held: list[str]) -> Facts:
    view = await tasks.today_view(session, today=today)
    all_tasks = await tasks.list_tasks(session)
    titles = {task.id: task.title for task in all_tasks}
    soon = [
        task
        for task in all_tasks
        if task.status != "done"
        and task.due_date is not None
        and today < task.due_date <= today + timedelta(days=SOON_DAYS)
    ]
    best = ranking.suggest_next_tasks(all_tasks, today=today, limit=1)
    calendar, note = await _calendar(session, now)
    return Facts(
        date=today,
        weekday=f"{today:%A}",
        start_with=best[0].title if best else None,
        start_with_reason=best[0].reason if best else None,
        overdue=[_line(t, titles) for t in view.overdue[:MAX_ITEMS]],
        due_today=[_line(t, titles) for t in view.due_today[:MAX_ITEMS]],
        due_soon=[_line(t, titles) for t in soon[:MAX_ITEMS]],
        in_progress=[_line(t, titles) for t in view.in_progress[:MAX_ITEMS]],
        blocked=[_line(t, titles) for t in view.blocked[:MAX_ITEMS]],
        calendar=calendar,
        calendar_note=note,
        held_pushes=held[:MAX_ITEMS],
    )


def _titles(lines: list[TaskLine]) -> str:
    return ", ".join(line.title for line in lines)


def template_text(facts: Facts) -> str:
    """The briefing without a model: short, factual, never empty."""
    parts: list[str] = []
    if facts.start_with:
        parts.append(f"Start with: {facts.start_with}.")
    if facts.overdue:
        parts.append(f"Overdue: {_titles(facts.overdue)}.")
    if facts.due_today:
        parts.append(f"Due today: {_titles(facts.due_today)}.")
    if facts.due_soon:
        soon = ", ".join(f"{t.title} ({t.due:%a})" for t in facts.due_soon if t.due)
        parts.append(f"Due soon: {soon}.")
    if facts.blocked:
        blocked = ", ".join(
            f"{t.title} (waits on {', '.join(t.waits_on)})" if t.waits_on else t.title
            for t in facts.blocked
        )
        parts.append(f"Blocked: {blocked}.")
    if facts.calendar is not None:
        if facts.calendar:
            events = "; ".join(f"{e.when} {e.summary}" for e in facts.calendar)
            parts.append(f"Calendar: {events}.")
        else:
            parts.append("Calendar: nothing in the next 24 hours.")
    elif facts.calendar_note:
        parts.append(f"{facts.calendar_note}.")
    if facts.held_pushes:
        parts.append(f"Held back yesterday: {'; '.join(facts.held_pushes)}.")
    if not (facts.start_with or facts.overdue or facts.due_today):
        parts.insert(0, "Nothing overdue or due today.")
    return " ".join(parts)
