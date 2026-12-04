"""The tasks feature's notification rules, on real Postgres with a fixed clock."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import dispatch
from app.core.notifications import Notification, RuleContext, rule_subscriptions, run_rule
from app.db import get_sessionmaker
from app.features.tasks import service
from app.features.tasks.rules import DueTomorrow, Reminder, Unblocked, list_titles
from app.features.tasks.schemas import TaskCreate, TaskOut, TaskPatch

NOW = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)  # 17:00 on Tue 8 Dec in Sydney
TODAY = date(2026, 12, 8)
TOMORROW = TODAY + timedelta(days=1)


def ctx() -> RuleContext:
    return RuleContext(now=NOW, today=TODAY, sessionmaker=get_sessionmaker())


async def task(session: AsyncSession, title: str, **fields: Any) -> TaskOut:
    created, _ = await service.create_task(session, TaskCreate(title=title, **fields))
    return created


async def test_due_tomorrow_lists_tomorrows_open_tasks(session: AsyncSession) -> None:
    await task(session, "Rerun K-fits", due_date=TOMORROW)
    await task(session, "Update figures", due_date=TOMORROW)
    await task(session, "Today", due_date=TODAY)
    [candidate] = await DueTomorrow().evaluate(ctx())
    assert candidate.dedupe_key == "due_tomorrow:2026-12-09"
    assert candidate.title == "2 tasks due tomorrow"
    assert candidate.body == "Rerun K-fits, Update figures"
    assert candidate.url == "/today"


async def test_due_tomorrow_says_nothing_when_nothing_is_due(session: AsyncSession) -> None:
    await task(session, "Today", due_date=TODAY)
    assert await DueTomorrow().evaluate(ctx()) == []


async def test_due_tomorrow_twice_sends_one_push(session: AsyncSession) -> None:
    await task(session, "Rerun K-fits", due_date=TOMORROW)
    assert len(await run_rule(get_sessionmaker(), DueTomorrow(), now=NOW)) == 1
    assert await run_rule(get_sessionmaker(), DueTomorrow(), now=NOW + timedelta(minutes=1)) == []


def test_long_lists_are_shortened() -> None:
    assert list_titles(["a", "b"]) == "a, b"
    assert list_titles(list("abcdef")) == "a, b, c, d and 2 more"


async def test_reminder_once_per_remind_at(session: AsyncSession) -> None:
    call = await task(
        session, "Call Sam", remind_at=NOW - timedelta(minutes=3), due_date=TOMORROW, project="ops"
    )
    [candidate] = await Reminder().evaluate(ctx())
    assert candidate.title == "Call Sam"
    assert candidate.body == "Due Wed 09 Dec · ops"
    assert candidate.url == f"/tasks/{call.id}"
    assert len(await run_rule(get_sessionmaker(), Reminder(), now=NOW)) == 1
    assert await run_rule(get_sessionmaker(), Reminder(), now=NOW + timedelta(minutes=5)) == []
    # Moving the reminder makes a new one.
    later = NOW + timedelta(minutes=10)
    await service.update_task(session, call.id, TaskPatch(remind_at=later))
    assert len(await run_rule(get_sessionmaker(), Reminder(), now=later)) == 1


async def test_finishing_the_last_dependency_pushes_unblocked(session: AsyncSession) -> None:
    fits = await task(session, "Rerun K-fits")
    figures = await task(session, "Update figures")
    await service.add_dependency(session, figures.id, fits.id)
    [subscription] = rule_subscriptions([Unblocked()], get_sessionmaker(), clock=lambda: NOW)
    sessionmaker = get_sessionmaker()
    await dispatch(sessionmaker, subscription)  # start the cursor at the head

    await service.update_task(session, fits.id, TaskPatch(status="done"))
    assert await dispatch(sessionmaker, subscription) == 1
    async with session.begin():
        [notification] = list(await session.scalars(select(Notification)))
    assert notification.title == "Unblocked: Update figures"
    assert notification.url == f"/tasks/{figures.id}"
    assert notification.rule == "tasks.unblocked"
