"""The owner's clock. Timestamps are stored in UTC; dates are the owner's local dates.

Convert to the owner's timezone only at the edges (docs/PLAN.md, Data model).
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.config import get_settings


def owner_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def now_utc() -> datetime:
    return datetime.now(UTC)


def owner_today(now: datetime | None = None) -> date:
    """The owner's current calendar date. `now` must be timezone-aware."""
    return (now or now_utc()).astimezone(owner_tz()).date()


def owner_local_to_utc(naive: datetime) -> datetime:
    """Interpret a naive wall-clock time as the owner's local time."""
    return naive.replace(tzinfo=owner_tz()).astimezone(UTC)
