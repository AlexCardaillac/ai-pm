"""Google Calendar events: the normalised event type, the API protocol and its httpx
implementation. Tests and evals swap in `FakeCalendar` (fake.py) with `use_calendar`."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

from app.features.google.oauth import GoogleError, ReconnectNeeded, error_detail, http_client

EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
MAX_PAGES = 4  # 4 x 250 events is plenty for the windows the tools ask for


@dataclass(frozen=True)
class CalendarEvent:
    id: str
    summary: str
    start: datetime  # timezone-aware; an all-day event starts at the owner's midnight
    end: datetime  # exclusive
    all_day: bool = False
    busy: bool = True  # False for "show as free" and for events the owner declined
    description: str = ""
    link: str | None = None


@dataclass(frozen=True)
class NewEvent:
    summary: str
    start: datetime  # timezone-aware
    end: datetime
    description: str = ""


class CalendarApi(Protocol):
    async def list_events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        """Events overlapping [start, end), recurring ones expanded, by start time."""
        ...

    async def create_event(self, new: NewEvent) -> CalendarEvent: ...


# --- parsing Google's event resources --------------------------------------------------------


def _when(value: dict[str, Any], tz: ZoneInfo) -> tuple[datetime, bool]:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"]), False
    day = date.fromisoformat(value["date"])
    return datetime.combine(day, time(), tzinfo=tz), True


def parse_event(item: dict[str, Any], tz: ZoneInfo) -> CalendarEvent | None:
    """One `events#event` resource, or None for a cancelled one."""
    if item.get("status") == "cancelled":
        return None
    start, all_day = _when(item["start"], tz)
    end, _ = _when(item["end"], tz)
    attendees: list[dict[str, Any]] = item.get("attendees", [])
    declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in attendees)
    return CalendarEvent(
        id=item["id"],
        summary=item.get("summary") or "(no title)",
        start=start,
        end=end,
        all_day=all_day,
        busy=item.get("transparency") != "transparent" and not declined,
        description=item.get("description") or "",
        link=item.get("htmlLink"),
    )


# --- the real API ----------------------------------------------------------------------------


class HttpCalendar:
    """The owner's primary calendar, with an access token from service.access_token()."""

    def __init__(self, access_token: str, tz: ZoneInfo) -> None:
        self._headers = {"Authorization": f"Bearer {access_token}"}
        self._tz = tz

    def _check(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code in (401, 403):
            raise ReconnectNeeded(
                f"Google refused calendar access ({error_detail(response)}). Connect Google again."
            )
        if response.status_code >= 400:
            raise GoogleError(f"Google Calendar failed ({error_detail(response)})")
        data: dict[str, Any] = response.json()
        return data

    async def list_events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        params: dict[str, str] = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": "250",
            "timeZone": self._tz.key,
        }
        events: list[CalendarEvent] = []
        try:
            async with http_client(self._headers) as http:
                for _ in range(MAX_PAGES):
                    data = self._check(await http.get(EVENTS_URL, params=params))
                    for item in data.get("items", []):
                        event = parse_event(item, self._tz)
                        if event is not None:
                            events.append(event)
                    page = data.get("nextPageToken")
                    if not page:
                        break
                    params["pageToken"] = page
        except httpx.HTTPError as exc:
            raise GoogleError(f"Can't reach Google Calendar ({type(exc).__name__})") from exc
        return events

    async def create_event(self, new: NewEvent) -> CalendarEvent:
        body = {
            "summary": new.summary,
            "description": new.description,
            "start": {"dateTime": new.start.isoformat(), "timeZone": self._tz.key},
            "end": {"dateTime": new.end.isoformat(), "timeZone": self._tz.key},
        }
        try:
            async with http_client(self._headers) as http:
                data = self._check(await http.post(EVENTS_URL, json=body))
        except httpx.HTTPError as exc:
            raise GoogleError(f"Can't reach Google Calendar ({type(exc).__name__})") from exc
        event = parse_event(data, self._tz)
        if event is None:
            raise GoogleError("Google cancelled the new event")
        return event


# --- the override for tests and evals --------------------------------------------------------

_override: CalendarApi | None = None


@contextmanager
def use_calendar(calendar: CalendarApi) -> Iterator[None]:
    """Use `calendar` instead of Google, connected or not (tests and evals)."""
    global _override
    previous, _override = _override, calendar
    try:
        yield
    finally:
        _override = previous


def calendar_override() -> CalendarApi | None:
    return _override


def overlaps(event: CalendarEvent, start: datetime, end: datetime) -> bool:
    return event.start < end and event.end > start


def local_midnight(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time(), tzinfo=tz)
