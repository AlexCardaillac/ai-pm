"""Building, storing, dismissing and sending the briefing, on real Postgres."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.clock import owner_today
from app.core.events import Event
from app.core.notifications import READY_EVENT, Notification
from app.features.briefing import service
from app.features.briefing.tests.conftest import Models
from app.features.chat.service import usage_today
from app.features.google.client import CalendarEvent, use_calendar
from app.features.google.fake import FakeCalendar
from app.features.tasks import service as tasks
from app.features.tasks.schemas import TaskCreate

SYDNEY = ZoneInfo("Australia/Sydney")
NOW = datetime(2026, 12, 7, 7, 30, tzinfo=SYDNEY)  # Monday
TODAY = date(2026, 12, 7)


@pytest.fixture
def calendar() -> Iterator[FakeCalendar]:
    start = NOW.replace(hour=10)
    fake = FakeCalendar(
        events=[
            CalendarEvent(id="d", summary="Dentist", start=start, end=start + timedelta(hours=1)),
            CalendarEvent(
                id="f", summary="Optional", start=start, end=start + timedelta(hours=1), busy=False
            ),
        ]
    )
    with use_calendar(fake):
        yield fake


async def add(session: AsyncSession, title: str, *, due: date | None = None) -> None:
    await tasks.create_task(session, TaskCreate(title=title, due_date=due))


async def hold(session: AsyncSession, title: str) -> int:
    """A push the daily limit held back yesterday."""
    async with session.begin():
        row = Notification(
            rule="tasks.reminder",
            dedupe_key=f"held:{title}",
            kind="info",
            title=title,
            body="",
            url="/today",
            tag="tasks.reminder",
            status="pending",
            hold_reason="daily_limit",
            created_at=NOW - timedelta(hours=14),
        )
        session.add(row)
        await session.flush()
        return row.id


async def test_the_first_call_writes_it_and_later_calls_reuse_it(
    session: AsyncSession, models: Models, calendar: FakeCalendar
) -> None:
    await add(session, "Submit the grant report", due=TODAY)
    await add(session, "Pay the electricity bill", due=TODAY - timedelta(days=2))
    held = await hold(session, "Order business cards")
    models.planning.append(AIMessage("Pay the bill, then the grant report. Dentist at 10."))

    briefing, created = await service.ensure_today(session, now=NOW)
    assert created
    assert (briefing.date, briefing.source, briefing.model) == (TODAY, "planning", "planning-m")
    assert briefing.text == "Pay the bill, then the grant report. Dentist at 10."

    # The facts went to the model: tasks, the busy event only, and the held push.
    [messages] = models.scripted("planning").seen
    facts = messages[1].text
    assert "Pay the electricity bill" in facts and "Submit the grant report" in facts
    assert "Dentist" in facts and "Optional" not in facts
    assert "Order business cards" in facts

    again, created_again = await service.ensure_today(session, now=NOW + timedelta(minutes=1))
    assert not created_again
    assert again == briefing
    assert len(models.scripted("planning").seen) == 1  # no second model request

    async with session.begin():
        row = await session.get(Notification, held, populate_existing=True)
        assert row is not None
        assert (row.status, row.hold_reason) == ("summarized", "daily_limit")


async def test_its_model_request_counts_in_the_planning_quota(
    session: AsyncSession, models: Models
) -> None:
    models.planning.append(AIMessage("All clear."))
    await service.ensure_today(session, now=NOW)
    # Usage counts by when the request happened (the real clock), not by the briefing's date.
    usage = await usage_today(
        session, today=owner_today(), planning_model="planning-m", planning_quota=18
    )
    assert usage.planning_used == 1
    assert usage.model_calls == {"planning-m": 1}


async def test_a_used_up_quota_writes_with_the_routine_model(
    session: AsyncSession, models: Models, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "planning_daily_quota", 0)
    models.routine.append(AIMessage("All clear."))
    briefing, _ = await service.ensure_today(session, now=NOW)
    assert briefing.source == "routine"
    assert models.scripted("planning").seen == []


async def test_without_a_model_key_the_template_is_stored(session: AsyncSession) -> None:
    await add(session, "Submit the grant report", due=TODAY)
    briefing, _ = await service.ensure_today(session, now=NOW)
    assert briefing.source == "template"
    assert briefing.text.startswith("Start with: Submit the grant report.")


async def test_dismiss_then_send_now_shows_and_pushes_it_again(
    session: AsyncSession, models: Models
) -> None:
    models.planning.append(AIMessage("All clear."))
    await service.ensure_today(session, now=NOW)
    await service.dismiss(session, today=TODAY, now=NOW)
    assert (await service.get_today(session, today=TODAY)).briefing.dismissed  # type: ignore[union-attr]

    sent = await service.send_now(session, now=NOW + timedelta(hours=14))  # in quiet hours
    assert not sent.dismissed
    async with session.begin():
        rows = (await session.scalars(select(Notification))).all()
        assert [(n.rule, n.status, n.url, n.title) for n in rows] == [
            ("briefing.morning", "queued", "/today", "Morning briefing")
        ]
        ready = await session.scalars(select(Event).where(Event.type == READY_EVENT))
        assert len(ready.all()) == 1
