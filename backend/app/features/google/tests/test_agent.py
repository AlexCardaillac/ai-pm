"""'Find two hours for X this week': the agent finds a slot, and booking it waits for the
owner's approval. Scripted models, in-process MCP servers, FakeCalendar. "This week" routes
to the planning model (app.core.routing)."""

from collections.abc import Iterator
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.core.fake_llm import tool_call
from app.features.chat.tests.conftest import Script, new_thread, resume, say, send, then_call
from app.features.google import tools
from app.features.google.client import CalendarEvent, use_calendar
from app.features.google.fake import FakeCalendar

SYDNEY = ZoneInfo("Australia/Sydney")
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=SYDNEY)  # Monday


@pytest.fixture
def calendar(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCalendar]:
    monkeypatch.setattr(tools, "now", lambda: NOW)
    busy = CalendarEvent(
        id="m", summary="Lab meeting", start=NOW.replace(hour=9), end=NOW.replace(hour=12)
    )
    fake = FakeCalendar(events=[busy])
    with use_calendar(fake):
        yield fake


async def book_two_hours(chat: httpx.AsyncClient, script: Script) -> tuple[str, dict[str, object]]:
    thread_id = await new_thread(chat)
    script.planning.extend(
        [
            tool_call("find_free_slots", duration_minutes=120),
            then_call(
                "create_event",
                lambda slots: {
                    "summary": "Write the report",
                    **{k: slots[0][k] for k in ("start", "end")},
                },
            ),
        ]
    )
    status, events = await send(chat, thread_id, "Find two hours for the report this week")
    assert status == 200
    approval = next(data for event, data in events if event == "approval_required")
    [action] = approval["actions"]
    return thread_id, action


async def test_booking_a_found_slot_waits_for_approval(
    chat: httpx.AsyncClient, script: Script, calendar: FakeCalendar
) -> None:
    thread_id, action = await book_two_hours(chat, script)
    assert action["name"] == "create_event"
    assert action["description"] == 'Book "Write the report" Mon 7 Dec 12:00\u201314:00'
    assert calendar.created == []  # nothing booked yet

    script.planning.append(say("Booked."))
    assert (await resume(chat, thread_id, {"type": "approve"})).status_code == 200
    [booked] = calendar.created
    assert (booked.start, booked.end) == (NOW.replace(hour=12), NOW.replace(hour=14))


async def test_a_rejected_booking_books_nothing(
    chat: httpx.AsyncClient, script: Script, calendar: FakeCalendar
) -> None:
    thread_id, _ = await book_two_hours(chat, script)
    script.planning.append(say("OK, I didn't book it."))
    assert (await resume(chat, thread_id, {"type": "reject"})).status_code == 200
    assert calendar.created == []
