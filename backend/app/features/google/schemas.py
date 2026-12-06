from datetime import datetime, time
from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

type ConnectionStatus = Literal["not_configured", "not_connected", "connected", "needs_reconnect"]


class WorkingHours(BaseModel):
    """When free slots may be offered, in the owner's timezone. Stored under settings key
    "google"."""

    work_start: time = time(9)
    work_end: time = time(17, 30)
    work_days: list[int] = Field(
        default=[0, 1, 2, 3, 4], description="Weekdays slots may fall on, Monday = 0"
    )

    @field_validator("work_start", "work_end")
    @classmethod
    def _whole_minutes(cls, value: time) -> time:
        if value.second or value.microsecond:
            raise ValueError("Use whole minutes")
        return value.replace(tzinfo=None)

    @field_validator("work_days")
    @classmethod
    def _valid_days(cls, value: list[int]) -> list[int]:
        if not value:
            raise ValueError("Pick at least one day")
        if any(day < 0 or day > 6 for day in value):
            raise ValueError("Days go from 0 (Monday) to 6 (Sunday)")
        if len(set(value)) != len(value):
            raise ValueError("A day is listed twice")
        return sorted(value)

    @model_validator(mode="after")
    def _start_before_end(self) -> Self:
        if self.work_start >= self.work_end:
            raise ValueError("The working day must end after it starts")
        return self


class GoogleStatus(BaseModel):
    status: ConnectionStatus
    scopes: list[str] = []
    connected_at: datetime | None = None
    error: str | None = Field(default=None, description="Why a reconnect is needed")


class ConnectOut(BaseModel):
    authorization_url: str = Field(description="Open this page to let the app use the calendar")
