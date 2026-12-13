"""An in-memory calendar for tests and evals (`with use_calendar(FakeCalendar(...)):`)."""

from dataclasses import dataclass, field
from datetime import datetime

from app.features.google.client import CalendarEvent, NewEvent, overlaps


@dataclass
class FakeCalendar:
    events: list[CalendarEvent] = field(default_factory=list[CalendarEvent])
    created: list[NewEvent] = field(default_factory=list[NewEvent])
    listed: list[tuple[datetime, datetime]] = field(default_factory=list[tuple[datetime, datetime]])

    async def list_events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        self.listed.append((start, end))
        found = [event for event in self.events if overlaps(event, start, end)]
        return sorted(found, key=lambda event: event.start)

    async def create_event(self, new: NewEvent) -> CalendarEvent:
        self.created.append(new)
        event = CalendarEvent(
            id=f"fake-{len(self.created)}",
            summary=new.summary,
            start=new.start,
            end=new.end,
            description=new.description,
            link=f"https://calendar.example.test/event/{len(self.created)}",
        )
        self.events.append(event)
        return event
