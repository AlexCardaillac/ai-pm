"""Settings and notification history: `GET/PATCH /settings`, `GET /notifications`.

Core routes, because quiet hours and the rule switches belong to the pipeline, which is core.
"""

from datetime import datetime, time
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core import notifications
from app.core.features import Feature, all_rules
from app.core.notifications import (
    HoldReason,
    NotificationKind,
    NotificationPrefs,
    NotificationStatus,
    Rule,
)
from app.db import get_session

router = APIRouter(tags=["settings"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class QuietHours(BaseModel):
    start: time = Field(description="Owner's local time; start == end turns quiet hours off")
    end: time


class RuleToggle(BaseModel):
    name: str
    label: str
    enabled: bool


class SettingsOut(BaseModel):
    timezone: str = Field(description="From TIMEZONE in .env; read-only here")
    quiet_hours: QuietHours
    rules: list[RuleToggle]


class SettingsPatch(BaseModel):
    quiet_hours: QuietHours | None = None
    rules: dict[str, bool] | None = Field(default=None, description="Rule name -> on/off")


class NotificationOut(BaseModel):
    id: int
    rule: str
    kind: NotificationKind
    title: str
    body: str
    url: str
    status: NotificationStatus
    hold_reason: HoldReason | None
    error: str | None
    created_at: datetime
    sent_at: datetime | None


def get_rules(request: Request) -> list[Rule]:
    features: list[Feature] = request.app.state.features
    return all_rules(features)


RulesDep = Annotated[list[Rule], Depends(get_rules)]


def _out(prefs: NotificationPrefs, rules: list[Rule]) -> SettingsOut:
    return SettingsOut(
        timezone=get_settings().timezone,
        quiet_hours=QuietHours(start=prefs.quiet_start, end=prefs.quiet_end),
        rules=[
            RuleToggle(name=rule.name, label=rule.label, enabled=prefs.enabled(rule.name))
            for rule in rules
        ],
    )


@router.get("/settings")
async def read_settings(session: SessionDep, rules: RulesDep) -> SettingsOut:
    return _out(await notifications.read_prefs(session), rules)


@router.patch("/settings")
async def update_settings(body: SettingsPatch, session: SessionDep, rules: RulesDep) -> SettingsOut:
    """Only the fields sent change. 422 `unknown_rule` for a rule that isn't loaded."""
    prefs = await notifications.change_prefs(
        session,
        quiet_start=body.quiet_hours.start if body.quiet_hours else None,
        quiet_end=body.quiet_hours.end if body.quiet_hours else None,
        rules=body.rules,
        known_rules={rule.name for rule in rules},
    )
    return _out(prefs, rules)


@router.get("/notifications", tags=["notifications"])
async def recent_notifications(
    session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[NotificationOut]:
    """The newest notifications first, whatever happened to them (sent, held, failed...)."""
    rows = await notifications.list_recent(session, limit=limit)
    return [NotificationOut.model_validate(row, from_attributes=True) for row in rows]
