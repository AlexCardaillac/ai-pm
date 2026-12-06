"""The morning briefing rule: weekdays, from the saved time until 11:00, once a day."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.notifications import NotificationPrefs, run_rule, save_prefs
from app.db import get_sessionmaker
from app.features.briefing import service
from app.features.briefing.rules import MorningBriefing
from app.features.briefing.schemas import BriefingSettings
from app.features.briefing.tests.conftest import Models

SYDNEY = ZoneInfo("Australia/Sydney")


def at(day: int, hour: int, minute: int = 0, *, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=SYDNEY)


async def run(now: datetime) -> list[str]:
    return [n.dedupe_key for n in await run_rule(get_sessionmaker(), MorningBriefing(), now=now)]


@pytest.mark.parametrize(
    "now",
    [
        at(7, 7, 29),  # Monday, a minute early
        at(7, 11, 0),  # Monday, too late for a late briefing
        at(12, 7, 30),  # Saturday
        at(13, 9, 0),  # Sunday
    ],
)
async def test_no_briefing_outside_the_window(session: AsyncSession, now: datetime) -> None:
    assert await run(now) == []
    assert (await service.get_today(session, today=now.date())).briefing is None


async def test_one_briefing_and_one_push_per_weekday(session: AsyncSession, models: Models) -> None:
    models.planning.append(AIMessage("Grant report first."))
    assert await run(at(7, 7, 30)) == ["briefing:2026-12-07"]
    assert await run(at(7, 7, 31)) == []  # stored and already pushed
    assert len(models.scripted("planning").seen) == 1


async def test_a_late_start_still_sends_it_before_eleven(
    session: AsyncSession, models: Models
) -> None:
    models.planning.append(AIMessage("Late but useful."))
    assert await run(at(8, 10, 59)) == ["briefing:2026-12-08"]


async def test_the_saved_time_moves_it(session: AsyncSession, models: Models) -> None:
    await service.save_settings(session, BriefingSettings(time=time(9, 15)))
    assert await run(at(7, 9, 14)) == []
    models.planning.append(AIMessage("Later today."))
    assert await run(at(7, 9, 15)) == ["briefing:2026-12-07"]


async def test_a_switched_off_briefing_spends_no_model_request(session: AsyncSession) -> None:
    async with session.begin():
        await save_prefs(session, NotificationPrefs(disabled_rules=["briefing.morning"]))
    assert await run(at(7, 7, 30)) == []  # models fixture not used: a call would fail
    assert (await service.get_today(session, today=at(7, 0).date())).briefing is None


async def test_the_first_monday_of_daylight_time(session: AsyncSession, models: Models) -> None:
    # Sydney moved its clocks on Sunday 4 October 2026; 07:30 is still 07:30 local.
    models.planning.append(AIMessage("Clocks went forward."))
    assert await run(at(5, 7, 29, month=10)) == []
    assert await run(at(5, 7, 30, month=10)) == ["briefing:2026-10-05"]


def test_the_schedule_covers_every_possible_time() -> None:
    assert MorningBriefing.schedule == "* 5-10 * * 1-5"
    with pytest.raises(ValueError):
        BriefingSettings(time=time(4, 59))
    with pytest.raises(ValueError):
        BriefingSettings(time=time(10, 31))
