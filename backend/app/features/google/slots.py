"""Free time in the owner's calendar, so the model never does calendar arithmetic.

Slots fall inside working hours on working days, outside quiet hours, and clear of busy
events. Everything is computed in UTC; wall-clock times become instants per local day, so a
daylight-saving change shortens or lengthens that day instead of shifting it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.features.google.client import CalendarEvent
from app.features.google.schemas import WorkingHours

STEP = timedelta(minutes=15)
DAY_MINUTES = 24 * 60

type Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Slot:
    start: datetime  # in the owner's timezone
    end: datetime  # start + duration
    free_until: datetime  # the free gap goes on until here


def _minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def _instant(day: date, minutes: int, tz: ZoneInfo) -> datetime:
    """`minutes` after the owner's midnight on `day`, by the wall clock (1440 = next day)."""
    if minutes >= DAY_MINUTES:
        day, minutes = day + timedelta(days=1), minutes - DAY_MINUTES
    local = datetime.combine(day, time(minutes // 60, minutes % 60), tzinfo=tz)
    return local.astimezone(UTC)


def _subtract(pieces: list[tuple[int, int]], cut: tuple[int, int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in pieces:
        if cut[1] <= start or cut[0] >= end:
            out.append((start, end))
            continue
        if start < cut[0]:
            out.append((start, cut[0]))
        if cut[1] < end:
            out.append((cut[1], end))
    return out


def _allowed(
    day: date, hours: WorkingHours, quiet: tuple[time, time] | None, tz: ZoneInfo
) -> list[Interval]:
    """The day's working hours minus quiet hours, as UTC instants."""
    if day.weekday() not in hours.work_days:
        return []
    pieces = [(_minutes(hours.work_start), _minutes(hours.work_end))]
    if quiet is not None and quiet[0] != quiet[1]:
        start, end = _minutes(quiet[0]), _minutes(quiet[1])
        cuts = [(start, end)] if start < end else [(0, end), (start, DAY_MINUTES)]
        for cut in cuts:
            pieces = _subtract(pieces, cut)
    return [(_instant(day, start, tz), _instant(day, end, tz)) for start, end in pieces]


def _busy(events: Iterable[CalendarEvent]) -> list[Interval]:
    """Busy events as merged, sorted UTC intervals."""
    spans = sorted(
        (event.start.astimezone(UTC), event.end.astimezone(UTC))
        for event in events
        if event.busy and event.end > event.start
    )
    merged: list[Interval] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _free(interval: Interval, busy: list[Interval]) -> list[Interval]:
    gaps: list[Interval] = []
    cursor, end = interval
    for busy_start, busy_end in busy:
        if busy_end <= cursor:
            continue
        if busy_start >= end:
            break
        if busy_start > cursor:
            gaps.append((cursor, busy_start))
        cursor = max(cursor, busy_end)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def _round_up(instant: datetime) -> datetime:
    """Up to the next quarter hour (whole-quarter offsets make this the local quarter too)."""
    floor = instant.replace(minute=instant.minute - instant.minute % 15, second=0, microsecond=0)
    return floor if floor == instant else floor + STEP


def find_free_slots(
    events: Iterable[CalendarEvent],
    *,
    window_start: datetime,
    window_end: datetime,
    duration: timedelta,
    hours: WorkingHours,
    tz: ZoneInfo,
    quiet: tuple[time, time] | None = None,
    limit: int = 5,
) -> list[Slot]:
    """The earliest start in each free gap that fits `duration`, in time order.

    `window_start` and `window_end` are timezone-aware. Starts are rounded up to a quarter
    hour. `quiet` is the notification quiet hours (start, end), possibly across midnight.
    """
    window = (window_start.astimezone(UTC), window_end.astimezone(UTC))
    if window[0] >= window[1] or duration <= timedelta(0) or limit <= 0:
        return []
    busy = _busy(events)
    found: list[Slot] = []
    day = window_start.astimezone(tz).date()
    last = window_end.astimezone(tz).date()
    while day <= last:
        for allowed_start, allowed_end in _allowed(day, hours, quiet, tz):
            start, end = max(allowed_start, window[0]), min(allowed_end, window[1])
            if start >= end:
                continue
            for gap_start, gap_end in _free((start, end), busy):
                slot_start = _round_up(gap_start)
                if slot_start + duration <= gap_end:
                    found.append(
                        Slot(
                            start=slot_start.astimezone(tz),
                            end=(slot_start + duration).astimezone(tz),
                            free_until=gap_end.astimezone(tz),
                        )
                    )
                    if len(found) == limit:
                        return found
        day += timedelta(days=1)
    return found
