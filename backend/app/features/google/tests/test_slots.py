"""find_free_slots on fixture calendars, in the owner's timezone (Australia/Sydney).

December 2026: Monday 7 to Sunday 13. Sydney is on daylight time (UTC+11). DST starts on
Sunday 4 October 2026 (02:00 -> 03:00) and ends on Sunday 4 April 2027 (03:00 -> 02:00).
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.features.google.client import CalendarEvent
from app.features.google.schemas import WorkingHours
from app.features.google.slots import Slot, find_free_slots

SYDNEY = ZoneInfo("Australia/Sydney")
HOUR = timedelta(hours=1)


def at(day: int, hour: int, minute: int = 0, *, month: int = 12, year: int = 2026) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=SYDNEY)


def event(start: datetime, end: datetime, **kwargs: object) -> CalendarEvent:
    return CalendarEvent(id=f"e{start:%d%H%M}", summary="Busy", start=start, end=end, **kwargs)  # type: ignore[arg-type]


def all_day(first: date, last: date, **kwargs: object) -> CalendarEvent:
    """An all-day event from `first` to `last` inclusive, as the client normalises it."""
    start = datetime.combine(first, time(), tzinfo=SYDNEY)
    end = datetime.combine(last + timedelta(days=1), time(), tzinfo=SYDNEY)
    return event(start, end, all_day=True, **kwargs)


def slots(
    events: list[CalendarEvent],
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    hours: float = 2,
    working: WorkingHours | None = None,
    quiet: tuple[time, time] | None = None,
    limit: int = 10,
) -> list[Slot]:
    return find_free_slots(
        events,
        window_start=start or at(7, 0),
        window_end=end or at(14, 0),
        duration=timedelta(hours=hours),
        hours=working or WorkingHours(),
        tz=SYDNEY,
        quiet=quiet,
        limit=limit,
    )


def real(start: datetime, end: datetime) -> timedelta:
    """Elapsed time. Subtracting two datetimes in the same zone gives the wall-clock gap."""
    return end.astimezone(UTC) - start.astimezone(UTC)


def starts(found: list[Slot]) -> list[datetime]:
    return [slot.start for slot in found]


def test_an_empty_week_gives_the_start_of_each_working_day() -> None:
    found = slots([])
    assert starts(found) == [at(day, 9) for day in (7, 8, 9, 10, 11)]  # not Sat 12, Sun 13
    first = found[0]
    assert first.end == at(7, 11)
    assert first.free_until == at(7, 17, 30)
    assert first.start.tzinfo == SYDNEY  # returned in the owner's timezone


def test_overlapping_events_merge_into_one_busy_block() -> None:
    busy = [
        event(at(7, 10), at(7, 11)),
        event(at(7, 10, 30), at(7, 12)),
        event(at(7, 11), at(7, 11, 30)),
    ]
    found = slots(busy, end=at(8, 0))
    assert [(s.start, s.free_until) for s in found] == [(at(7, 12), at(7, 17, 30))]


def test_a_gap_that_is_too_short_is_skipped() -> None:
    busy = [event(at(7, 10, 30), at(7, 16))]  # 09:00-10:30 is only 90 minutes
    assert starts(slots(busy, end=at(8, 0))) == []
    assert starts(slots(busy, end=at(8, 0), hours=1.5)) == [at(7, 9), at(7, 16)]


def test_starts_are_rounded_up_to_a_quarter_hour() -> None:
    busy = [event(at(7, 9), at(7, 12, 10))]
    assert starts(slots(busy, end=at(8, 0))) == [at(7, 12, 15)]
    # The window can start mid-day too, e.g. "now".
    assert starts(slots([], start=at(7, 14, 7), end=at(8, 0))) == [at(7, 14, 15)]


def test_a_slot_may_end_exactly_at_the_end_of_the_working_day() -> None:
    assert starts(slots([event(at(7, 9), at(7, 15, 30))], end=at(8, 0))) == [at(7, 15, 30)]
    assert starts(slots([event(at(7, 9), at(7, 15, 35))], end=at(8, 0))) == []


def test_the_window_end_cuts_a_gap() -> None:
    assert slots([], end=at(7, 10, 30)) == []
    [slot] = slots([], end=at(7, 11))
    assert slot.free_until == at(7, 11)


def test_a_busy_all_day_event_blocks_the_whole_day() -> None:
    busy = [all_day(date(2026, 12, 8), date(2026, 12, 9))]  # Tue and Wed
    assert starts(slots(busy)) == [at(7, 9), at(10, 9), at(11, 9)]


def test_free_and_declined_events_do_not_block() -> None:
    events = [
        all_day(date(2026, 12, 8), date(2026, 12, 8), busy=False),  # "show as free"
        event(at(7, 8), at(7, 18), busy=False),  # declined
    ]
    assert starts(slots(events, end=at(9, 0))) == [at(7, 9), at(8, 9)]


def test_an_event_across_midnight_blocks_both_days() -> None:
    busy = [event(at(7, 16), at(8, 10))]
    found = slots(busy, end=at(9, 0))
    assert [(s.start, s.free_until) for s in found] == [
        (at(7, 9), at(7, 16)),
        (at(8, 10), at(8, 17, 30)),
    ]


def test_quiet_hours_inside_the_working_day_are_skipped() -> None:
    found = slots([], end=at(8, 0), quiet=(time(13), time(14)))
    assert [(s.start, s.free_until) for s in found] == [
        (at(7, 9), at(7, 13)),
        (at(7, 14), at(7, 17, 30)),
    ]


def test_quiet_hours_across_midnight_trim_early_and_late_hours() -> None:
    working = WorkingHours(work_start=time(6), work_end=time(23))
    found = slots([], end=at(8, 0), working=working, quiet=(time(21, 30), time(7, 30)))
    assert [(s.start, s.free_until) for s in found] == [(at(7, 7, 30), at(7, 21, 30))]


def test_custom_working_days_include_the_weekend() -> None:
    working = WorkingHours(work_days=[5, 6])  # Saturday and Sunday only
    assert starts(slots([], working=working)) == [at(12, 9), at(13, 9)]


def test_the_limit_caps_the_number_of_slots() -> None:
    assert starts(slots([], limit=2)) == [at(7, 9), at(8, 9)]


def test_an_empty_or_backwards_window_has_no_slots() -> None:
    assert slots([], start=at(9, 9), end=at(9, 9)) == []
    assert slots([], start=at(9, 9), end=at(8, 9)) == []


# --- daylight saving -------------------------------------------------------------------------


def test_working_days_keep_their_local_hours_across_the_dst_start() -> None:
    found = slots([], start=at(2, 0, month=10), end=at(6, 0, month=10))
    # Friday 2 October is UTC+10, Monday 5 October UTC+11: 09:00 local on both.
    assert starts(found) == [at(2, 9, month=10), at(5, 9, month=10)]
    assert [s.start.utcoffset() for s in found] == [timedelta(hours=10), timedelta(hours=11)]


def test_the_short_night_has_one_hour_fewer() -> None:
    # Sunday 4 October 2026: 01:00 to 04:00 on the clock is only two real hours.
    working = WorkingHours(work_start=time(1), work_end=time(4), work_days=[6])
    window = {"start": at(4, 0, month=10), "end": at(5, 0, month=10), "working": working}
    assert slots([], hours=3, **window) == []  # type: ignore[arg-type]
    [slot] = slots([], hours=2, **window)  # type: ignore[arg-type]
    assert slot.start == at(4, 1, month=10)
    assert real(slot.start, slot.end) == 2 * HOUR
    assert slot.end.astimezone(SYDNEY).hour == 4


def test_the_long_night_has_one_hour_more() -> None:
    # Sunday 4 April 2027: 01:00 to 04:00 on the clock is four real hours.
    working = WorkingHours(work_start=time(1), work_end=time(4), work_days=[6])
    window = {
        "start": at(4, 0, month=4, year=2027),
        "end": at(5, 0, month=4, year=2027),
        "working": working,
    }
    [slot] = slots([], hours=4, **window)  # type: ignore[arg-type]
    assert slot.start == at(4, 1, month=4, year=2027)
    assert real(slot.start, slot.free_until) == 4 * HOUR


def test_an_all_day_event_on_the_dst_day_covers_the_whole_local_day() -> None:
    working = WorkingHours(work_start=time(0), work_end=time(23, 45), work_days=[6])
    busy = [all_day(date(2026, 10, 4), date(2026, 10, 4))]
    found = slots(busy, start=at(3, 0, month=10), end=at(6, 0, month=10), working=working)
    assert found == []


# --- working hours -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields",
    [
        {"work_start": time(17), "work_end": time(9)},
        {"work_start": time(9), "work_end": time(9)},
        {"work_days": [7]},
        {"work_days": [1, 1]},
        {"work_days": []},
        {"work_start": time(9, 0, 30)},
    ],
)
def test_bad_working_hours_are_rejected(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        WorkingHours.model_validate(fields)


def test_working_days_are_sorted() -> None:
    assert WorkingHours(work_days=[4, 0, 2]).work_days == [0, 2, 4]
