import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, field_validator

type BriefingSource = Literal["planning", "routine", "fallback", "template"]

EARLIEST = dt.time(5, 0)
LATEST_START = dt.time(10, 30)


class BriefingSettings(BaseModel):
    """Stored under settings key "briefing". The briefing runs Monday to Friday."""

    time: dt.time = Field(default=dt.time(7, 30), description="Owner's local time, 05:00 to 10:30")

    @field_validator("time")
    @classmethod
    def _morning(cls, value: dt.time) -> dt.time:
        if value.second or value.microsecond:
            raise ValueError("Use whole minutes")
        value = value.replace(tzinfo=None)
        if not EARLIEST <= value <= LATEST_START:
            raise ValueError("Pick a time between 05:00 and 10:30")
        return value


class BriefingOut(BaseModel):
    id: int
    date: dt.date
    text: str
    source: BriefingSource = Field(
        description="planning or routine model, the fallback, or the template"
    )
    model: str | None
    created_at: dt.datetime
    dismissed: bool


class BriefingToday(BaseModel):
    date: dt.date
    briefing: BriefingOut | None
