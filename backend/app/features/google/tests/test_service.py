"""Token refresh, reconnects and the Calendar HTTP client, against a fake Google."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.events import Event
from app.features.google import oauth, service
from app.features.google.client import EVENTS_URL, HttpCalendar, NewEvent, parse_event
from app.features.google.oauth import GoogleNotConnected, ReconnectNeeded, TokenSet
from app.features.google.tests.conftest import ACCESS, REFRESH, FakeGoogle

SYDNEY = ZoneInfo("Australia/Sydney")
NOW = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)  # Monday 11:00 in Sydney


async def store(session: AsyncSession, *, expires_in: timedelta) -> None:
    tokens = TokenSet(
        access_token="old-access",
        refresh_token=REFRESH,
        expires_at=NOW + expires_in,
        scopes=oauth.CALENDAR_SCOPE,
    )
    await service._store(session, tokens, now=NOW)  # pyright: ignore[reportPrivateUsage]


async def test_no_test_can_reach_the_real_google() -> None:
    with pytest.raises(RuntimeError, match="must not call Google"):
        oauth.http_client()


async def test_not_connected_is_a_clear_error(session: AsyncSession) -> None:
    with pytest.raises(GoogleNotConnected, match="Connect Google"):
        await service.access_token(session, now=NOW)


async def test_a_fresh_token_is_used_as_is(session: AsyncSession, fake_google: FakeGoogle) -> None:
    await store(session, expires_in=timedelta(minutes=30))
    assert await service.access_token(session, now=NOW) == "old-access"
    assert fake_google.requests == []


async def test_an_expiring_token_is_refreshed_and_stored(
    session: AsyncSession, fake_google: FakeGoogle
) -> None:
    await store(session, expires_in=timedelta(seconds=30))
    assert await service.access_token(session, now=NOW) == f"{ACCESS}-1"
    [refresh] = fake_google.requests
    assert fake_google.form(refresh)["grant_type"] == "refresh_token"
    assert fake_google.form(refresh)["refresh_token"] == REFRESH
    # The new token is saved, and the refresh token kept (Google doesn't resend it).
    assert await service.access_token(session, now=NOW) == f"{ACCESS}-1"
    assert len(fake_google.requests) == 1


async def test_a_revoked_grant_needs_a_reconnect(
    session: AsyncSession, fake_google: FakeGoogle
) -> None:
    await store(session, expires_in=timedelta(0))
    fake_google.token_error = "invalid_grant"
    with pytest.raises(ReconnectNeeded, match="Connect Google again"):
        await service.access_token(session, now=NOW)
    status = await service.get_status(session)
    assert status.status == "needs_reconnect"
    assert status.error is not None and "invalid_grant" in status.error
    # From now on it fails fast, without asking Google again.
    with pytest.raises(ReconnectNeeded):
        await service.access_token(session, now=NOW)
    assert len(fake_google.requests) == 1


async def test_a_changed_encryption_key_needs_a_reconnect(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await store(session, expires_in=timedelta(hours=1))
    new_key = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "token_encryption_key", SecretStr(new_key))
    with pytest.raises(ReconnectNeeded, match="TOKEN_ENCRYPTION_KEY"):
        await service.access_token(session, now=NOW)
    assert (await service.get_status(session)).status == "needs_reconnect"


# --- the Calendar API ------------------------------------------------------------------------


def item(event_id: str, start: dict[str, str], end: dict[str, str], **extra: Any) -> dict[str, Any]:
    return {"id": event_id, "summary": event_id.title(), "start": start, "end": end, **extra}


def test_parse_event_normalises_googles_shapes() -> None:
    timed = parse_event(
        item(
            "talk",
            {"dateTime": "2026-12-08T10:00:00+11:00"},
            {"dateTime": "2026-12-08T11:00:00+11:00"},
        ),
        SYDNEY,
    )
    assert timed is not None and timed.busy and not timed.all_day
    assert timed.start == datetime(2026, 12, 8, 10, tzinfo=SYDNEY)

    holiday = parse_event(item("leave", {"date": "2026-12-24"}, {"date": "2026-12-27"}), SYDNEY)
    assert holiday is not None and holiday.all_day
    assert holiday.start == datetime(2026, 12, 24, tzinfo=SYDNEY)
    assert holiday.end == datetime(2026, 12, 27, tzinfo=SYDNEY)  # exclusive, as Google sends it

    free = parse_event(
        item("f", {"date": "2026-12-08"}, {"date": "2026-12-09"}, transparency="transparent"),
        SYDNEY,
    )
    assert free is not None and not free.busy

    attendees = [{"email": "a@example.test"}, {"self": True, "responseStatus": "declined"}]
    declined = parse_event(
        item(
            "d",
            {"dateTime": "2026-12-08T10:00:00Z"},
            {"dateTime": "2026-12-08T11:00:00Z"},
            attendees=attendees,
        ),
        SYDNEY,
    )
    assert declined is not None and not declined.busy

    untitled = parse_event(
        {"id": "u", "start": {"date": "2026-12-08"}, "end": {"date": "2026-12-09"}}, SYDNEY
    )
    assert untitled is not None and untitled.summary == "(no title)"
    assert (
        parse_event(
            {"id": "x", "status": "cancelled"}
            | item("x", {"date": "2026-12-08"}, {"date": "2026-12-09"}),
            SYDNEY,
        )
        is None
    )


async def test_listing_follows_pages_with_the_bearer_token(fake_google: FakeGoogle) -> None:
    fake_google.pages = [
        [
            item(
                "one",
                {"dateTime": "2026-12-08T10:00:00+11:00"},
                {"dateTime": "2026-12-08T11:00:00+11:00"},
            )
        ],
        [item("two", {"date": "2026-12-09"}, {"date": "2026-12-10"})],
    ]
    calendar = HttpCalendar("tok", SYDNEY)
    start = datetime(2026, 12, 7, tzinfo=SYDNEY)
    events = await calendar.list_events(start, start + timedelta(days=7))
    assert [e.id for e in events] == ["one", "two"]
    first, second = fake_google.calls(EVENTS_URL)
    assert first.headers["authorization"] == "Bearer tok"
    assert first.url.params["singleEvents"] == "true"
    assert first.url.params["timeZone"] == "Australia/Sydney"
    assert second.url.params["pageToken"] == "1"


async def test_a_refused_calendar_call_marks_a_reconnect(
    session: AsyncSession, fake_google: FakeGoogle
) -> None:
    await store(session, expires_in=timedelta(hours=1))
    fake_google.calendar_status = 401
    with pytest.raises(ReconnectNeeded, match="invalid credentials"):
        await service.list_events(session, start=NOW, end=NOW + timedelta(days=1), now=NOW)
    assert (await service.get_status(session)).status == "needs_reconnect"


async def test_google_being_down_is_a_502_kind_of_error(
    session: AsyncSession, fake_google: FakeGoogle
) -> None:
    await store(session, expires_in=timedelta(hours=1))
    fake_google.calendar_status = 503
    with pytest.raises(oauth.GoogleError, match="HTTP 503"):
        await service.list_events(session, start=NOW, end=NOW + timedelta(days=1), now=NOW)
    assert (await service.get_status(session)).status == "connected"


async def test_creating_an_event_records_an_event(
    session: AsyncSession, fake_google: FakeGoogle
) -> None:
    await store(session, expires_in=timedelta(hours=1))
    start = datetime(2026, 12, 8, 10, tzinfo=SYDNEY)
    new = NewEvent(summary="  Write the report ", start=start, end=start + timedelta(hours=2))
    created = await service.create_event(session, new, now=NOW)
    assert (created.id, created.summary) == ("new-1", "Write the report")
    [post] = [r for r in fake_google.calls(EVENTS_URL) if r.method == "POST"]
    body = json.loads(post.content)
    assert body["start"]["timeZone"] == body["end"]["timeZone"] == "Australia/Sydney"
    async with session.begin():
        [event] = (
            await session.scalars(select(Event).where(Event.type == "calendar.event_created"))
        ).all()
    assert (event.entity_type, event.entity_id) == ("calendar_event", "new-1")
    assert event.payload["summary"] == "Write the report"


@pytest.mark.parametrize(
    ("summary", "hours", "message"),
    [(" ", 1, "title"), ("x", 0, "end after"), ("x", -1, "end after"), ("x", 25, "24 hours")],
)
async def test_bad_events_are_refused_before_calling_google(
    session: AsyncSession, summary: str, hours: int, message: str
) -> None:
    start = datetime(2026, 12, 8, 10, tzinfo=SYDNEY)
    new = NewEvent(summary=summary, start=start, end=start + timedelta(hours=hours))
    with pytest.raises(service.Invalid, match=message):
        await service.create_event(session, new, now=NOW)


def test_http_errors_never_echo_the_request() -> None:
    response = httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad"})
    assert oauth.error_detail(response) == "invalid_grant: Bad"
    assert oauth.error_detail(httpx.Response(500, text="<html>")) == "HTTP 500"
