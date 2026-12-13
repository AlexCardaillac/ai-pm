"""Today's briefing: build it once a day, show it on Today, dismiss it, send it on demand."""

from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.app_settings import load_setting, save_setting
from app.core.clock import now_utc, owner_today
from app.core.events import emit
from app.core.notifications import (
    Candidate,
    held_for_briefing,
    mark_in_briefing,
    queue_now,
)
from app.features.briefing import writer
from app.features.briefing.facts import gather
from app.features.briefing.models import Briefing
from app.features.briefing.schemas import BriefingOut, BriefingSettings, BriefingToday
from app.features.chat.service import RUN_COMPLETED, usage_today

SETTINGS_KEY = "briefing"
RULE_NAME = "briefing.morning"
SEND_UNTIL = time(11, 0)  # a late briefing (worker was off) is still sent until then
PUSH_BODY_CHARS = 240


def _out(row: Briefing) -> BriefingOut:
    return BriefingOut(
        id=row.id,
        date=row.day,
        text=row.text,
        source=row.source,  # type: ignore[arg-type]
        model=row.model,
        created_at=row.created_at,
        dismissed=row.dismissed_at is not None,
    )


def candidate(briefing: BriefingOut) -> Candidate:
    text = briefing.text
    body = text if len(text) <= PUSH_BODY_CHARS else f"{text[: PUSH_BODY_CHARS - 1]}…"
    return Candidate(
        dedupe_key=f"briefing:{briefing.date.isoformat()}",
        title="Morning briefing",
        body=body,
        url="/today",
        tag=RULE_NAME,
    )


async def read_settings(session: AsyncSession) -> BriefingSettings:
    async with session.begin():
        return await load_setting(session, SETTINGS_KEY, BriefingSettings)


async def save_settings(session: AsyncSession, value: BriefingSettings) -> BriefingSettings:
    async with session.begin():
        await save_setting(session, SETTINGS_KEY, value)
    return value


async def _find(session: AsyncSession, day: date) -> Briefing | None:
    return await session.scalar(select(Briefing).where(Briefing.day == day))


async def get_today(session: AsyncSession, *, today: date) -> BriefingToday:
    async with session.begin():
        row = await _find(session, today)
        return BriefingToday(date=today, briefing=None if row is None else _out(row))


async def ensure_today(
    session: AsyncSession, *, now: datetime | None = None
) -> tuple[BriefingOut, bool]:
    """Today's briefing, writing it first if there is none. True if it was written now.

    The model call runs outside any transaction. Two callers racing both write, and the
    first insert wins."""
    now = now or now_utc()
    today = owner_today(now)
    async with session.begin():
        row = await _find(session, today)
        if row is not None:
            return _out(row), False
        held = await held_for_briefing(session)
        held_ids = [item.id for item in held]
        held_titles = [item.title for item in held]
    facts = await gather(session, now=now, today=today, held=held_titles)
    settings = get_settings()
    usage = await usage_today(
        session,
        today=today,
        planning_model=settings.llm_planning_model,
        planning_quota=settings.planning_daily_quota,
    )
    written = await writer.write(facts, planning_allowed=usage.planning_used < usage.planning_quota)
    async with session.begin():
        new_id = await session.scalar(
            insert(Briefing)
            .values(
                day=today,
                text=written.text,
                source=written.source,
                model=written.model,
                facts=facts.model_dump(mode="json"),
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=[Briefing.day])
            .returning(Briefing.id)
        )
        if written.model_calls:  # counts in today's usage and the planning quota
            await emit(
                session,
                RUN_COMPLETED,
                entity_type="briefing",
                entity_id=today.isoformat(),
                payload={
                    "source": "briefing",
                    "model_calls": written.model_calls,
                    "input_tokens": written.input_tokens,
                    "output_tokens": written.output_tokens,
                },
            )
        if new_id is not None:
            await mark_in_briefing(session, held_ids)
        row = await _find(session, today)
        assert row is not None
        return _out(row), new_id is not None


async def dismiss(session: AsyncSession, *, today: date, now: datetime | None = None) -> None:
    async with session.begin():
        row = await _find(session, today)
        if row is not None and row.dismissed_at is None:
            row.dismissed_at = now or now_utc()


async def send_now(session: AsyncSession, *, now: datetime | None = None) -> BriefingOut:
    """ "Send briefing now": write today's if needed, show the card again and push it, outside
    quiet hours and the daily limit (the owner asked for it)."""
    now = now or now_utc()
    briefing, _ = await ensure_today(session, now=now)
    async with session.begin():
        row = await _find(session, briefing.date)
        assert row is not None
        row.dismissed_at = None
        await queue_now(session, RULE_NAME, candidate(briefing), now=now)
        return _out(row)
