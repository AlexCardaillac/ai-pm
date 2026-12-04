"""The worker's schedule. Jobs aren't run here; the rules and pipeline have their own tests."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import Event, Subscription, emit
from app.core.features import load_features
from app.db import get_sessionmaker
from app.worker import build_scheduler, deliver_events

SYDNEY = ZoneInfo("Australia/Sydney")


def test_jobs_for_the_enabled_features() -> None:
    features = load_features(["tasks", "chat", "push"])
    scheduler = build_scheduler(features, get_sessionmaker(), SYDNEY)
    assert sorted(job.id for job in scheduler.get_jobs()) == [
        "events",
        "quiet_hours",
        "rule:tasks.due_tomorrow",
        "rule:tasks.reminder",
    ]
    [events] = [job for job in scheduler.get_jobs() if job.id == "events"]
    subscriptions = events.args[1]
    # Event rules first, then push, so one tick turns an approval into a sent push.
    assert [s.name for s in subscriptions][:2] == ["rule:tasks.unblocked", "rule:agent.approval"]
    assert subscriptions[-1].name.startswith("push:notification.ready:")


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        # Daylight saving starts on Sun 4 Oct 2026 (02:00 -> 03:00) ...
        (datetime(2026, 10, 3, 18, tzinfo=SYDNEY), datetime(2026, 10, 4, 17, tzinfo=SYDNEY)),
        # ... and ends on Sun 4 Apr 2027 (03:00 -> 02:00).
        (datetime(2027, 4, 3, 18, tzinfo=SYDNEY), datetime(2027, 4, 4, 17, tzinfo=SYDNEY)),
    ],
)
def test_due_tomorrow_fires_at_17_local_across_daylight_saving(
    after: datetime, expected: datetime
) -> None:
    trigger = CronTrigger.from_crontab("0 17 * * *", timezone=SYDNEY)
    fire = trigger.get_next_fire_time(None, after)
    assert fire is not None
    assert fire == expected
    assert fire.utcoffset() == expected.utcoffset()


async def test_a_failing_subscriber_does_not_stop_the_others(session: AsyncSession) -> None:
    seen: list[int] = []

    async def boom(_: AsyncSession, event: Event) -> None:
        raise RuntimeError("boom")

    async def ok(_: AsyncSession, event: Event) -> None:
        seen.append(event.id)

    subscriptions = [
        Subscription("test.boom", frozenset({"thing.x"}), boom),
        Subscription("test.ok", frozenset({"thing.x"}), ok),
    ]
    sessionmaker = get_sessionmaker()
    assert await deliver_events(sessionmaker, subscriptions) == 0  # creates the cursors
    async with session.begin():
        event = await emit(session, "thing.x", entity_type="thing", entity_id=1)
    assert await deliver_events(sessionmaker, subscriptions) == 1
    assert seen == [event.id]
