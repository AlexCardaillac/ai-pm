"""The google MCP server through an in-process MCP client, with a FakeCalendar."""

from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.notifications import NotificationPrefs, save_prefs
from app.features.google import service, tools
from app.features.google.client import CalendarEvent, use_calendar
from app.features.google.fake import FakeCalendar
from app.features.google.schemas import WorkingHours
from app.features.google.tools import describe_action, mcp

SYDNEY = ZoneInfo("Australia/Sydney")
NOW = datetime(2026, 12, 7, 8, 40, tzinfo=SYDNEY)  # Monday


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=SYDNEY)


@pytest.fixture
def calendar() -> Iterator[FakeCalendar]:
    fake = FakeCalendar(
        events=[
            CalendarEvent(id="standup", summary="Standup", start=at(7, 9), end=at(7, 9, 30)),
            CalendarEvent(id="review", summary="Paper review", start=at(8, 10), end=at(8, 12)),
            CalendarEvent(
                id="leave",
                summary="Leave",
                start=datetime.combine(date(2026, 12, 9), time(), tzinfo=SYDNEY),
                end=datetime.combine(date(2026, 12, 10), time(), tzinfo=SYDNEY),
                all_day=True,
            ),
        ]
    )
    with use_calendar(fake):
        yield fake


@pytest.fixture
async def call(
    session: AsyncSession, calendar: FakeCalendar, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Any]:
    monkeypatch.setattr(tools, "now", lambda: NOW)
    async with Client(mcp) as client:

        async def run(name: str, **args: Any) -> Any:
            result = await client.call_tool(name, args)
            return result.structured_content.get("result", result.structured_content)  # type: ignore[union-attr]

        yield run


async def test_the_server_has_the_calendar_tools_and_no_email() -> None:
    async with Client(mcp) as client:
        names = {tool.name for tool in await client.list_tools()}
    assert names == {"list_events", "find_free_slots", "create_event"}


async def test_list_events_for_one_day(call: Any, calendar: FakeCalendar) -> None:
    found = await call("list_events", start_date="2026-12-08", days=1)
    assert found == [
        {
            "id": "review",
            "summary": "Paper review",
            "start": "2026-12-08T10:00+11:00",
            "end": "2026-12-08T12:00+11:00",
            "all_day": False,
            "busy": True,
        }
    ]
    assert calendar.listed == [(at(8, 0), at(9, 0))]


async def test_list_events_defaults_to_a_week_from_today(call: Any) -> None:
    found = await call("list_events")
    assert [(e["id"], e["start"], e["end"]) for e in found] == [
        ("standup", "2026-12-07T09:00+11:00", "2026-12-07T09:30+11:00"),
        ("review", "2026-12-08T10:00+11:00", "2026-12-08T12:00+11:00"),
        ("leave", "2026-12-09", "2026-12-09"),  # all day: first and last day
    ]


async def test_find_free_slots_skips_busy_time_and_the_past(call: Any) -> None:
    found = await call("find_free_slots", duration_minutes=120, window_end="2026-12-10")
    assert [(s["start"], s["label"]) for s in found] == [
        ("2026-12-07T09:30+11:00", "Mon 7 Dec 09:30\u201311:30"),
        ("2026-12-08T12:00+11:00", "Tue 8 Dec 12:00\u201314:00"),
        ("2026-12-10T09:00+11:00", "Thu 10 Dec 09:00\u201311:00"),  # Wed 9 is leave
    ]
    assert found[0]["free_until"] == "2026-12-07T17:30+11:00"


async def test_find_free_slots_uses_the_saved_hours_and_quiet_hours(
    call: Any, session: AsyncSession
) -> None:
    await service.save_hours(session, WorkingHours(work_start=time(13), work_end=time(18)))
    async with session.begin():
        await save_prefs(session, NotificationPrefs(quiet_start=time(17), quiet_end=time(7)))
    found = await call(
        "find_free_slots",
        duration_minutes=60,
        window_start="2026-12-08T00:00",
        window_end="2026-12-08",
    )
    assert [(s["start"], s["free_until"]) for s in found] == [
        ("2026-12-08T13:00+11:00", "2026-12-08T17:00+11:00")
    ]


async def test_create_event_books_it_in_the_owners_timezone(
    call: Any, calendar: FakeCalendar
) -> None:
    created = await call(
        "create_event", summary="Write the report", start="2026-12-08T13:00", end="2026-12-08T15:00"
    )
    assert created["start"] == "2026-12-08T13:00+11:00"
    [new] = calendar.created
    assert (new.start, new.end) == (at(8, 13), at(8, 15))


async def test_errors_reach_the_model_as_messages(call: Any) -> None:
    with pytest.raises(ToolError, match="end after it starts"):
        await call("create_event", summary="x", start="2026-12-08T13:00", end="2026-12-08T12:00")
    with pytest.raises(ToolError, match="Can't read 'soon'"):
        await call("find_free_slots", duration_minutes=60, window_start="soon")


async def test_not_connected_tells_the_owner_what_to_do(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tools, "now", lambda: NOW)
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="Settings and tap Connect Google"):
            await client.call_tool("list_events", {})


async def test_describe_action_names_the_booking() -> None:
    args = {"summary": "Write the report", "start": "2026-12-08T10:00", "end": "2026-12-08T12:00"}
    assert await describe_action("create_event", args) == (
        'Book "Write the report" Tue 8 Dec 10:00\u201312:00'
    )
    overnight = {"summary": "Trip", "start": "2026-12-08T22:00", "end": "2026-12-09T06:00"}
    assert await describe_action("create_event", overnight) == (
        'Book "Trip" Tue 8 Dec 22:00 \u2013 Wed 9 Dec 06:00'
    )
    assert await describe_action("create_event", {"start": "nope", "end": "x"}) is None
    assert await describe_action("list_events", {}) is None


def test_a_date_window_end_includes_that_day() -> None:
    assert tools.parse_when("2026-12-08", end_of_day=True) == at(9, 0)
    assert tools.parse_when("2026-12-08T10:00Z") == datetime(
        2026, 12, 8, 10, tzinfo=ZoneInfo("UTC")
    )
    assert tools.parse_when("2026-12-08T10:00") - at(8, 10) == timedelta(0)
