"""Notification rules and the delivery pipeline (docs/PLAN.md, Notifications).

Code decides *when* to notify. Features declare `Rule`s; a rule returns `Candidate`s, and
every candidate goes through the same pipeline:

1. Insert into `notifications`. The unique `dedupe_key` drops repeats.
2. If the owner switched the rule off, mark it `suppressed`.
3. During quiet hours, hold it (`pending`, hold_reason `quiet_hours`). When quiet hours end,
   `flush_quiet_hours` sends everything held as one summary.
4. Past `DAILY_INFO_LIMIT` info pushes today, hold it (`pending`, hold_reason `daily_limit`)
   for the morning briefing (M5). Approvals don't count.
5. Otherwise mark it `queued` and emit `notification.ready`. The push feature subscribes to
   that event and sends it, so the core never imports a feature, and a crash before sending
   means the event is delivered again.

Functions that take a session run inside the caller's transaction, except `list_recent`.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    String,
    Text,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.core.app_settings import AppSetting, load_setting, save_setting
from app.core.clock import now_utc, owner_today, owner_tz
from app.core.errors import Invalid
from app.core.events import Event, Subscription, emit
from app.db import Base

type NotificationKind = Literal["info", "approval"]
type NotificationStatus = Literal["pending", "queued", "sent", "failed", "suppressed", "summarized"]
type HoldReason = Literal["quiet_hours", "daily_limit"]

KINDS: tuple[NotificationKind, ...] = ("info", "approval")
STATUSES: tuple[NotificationStatus, ...] = (
    "pending",
    "queued",
    "sent",
    "failed",
    "suppressed",
    "summarized",
)
DAILY_INFO_LIMIT = 6
READY_EVENT = "notification.ready"
SUMMARY_RULE = "notifications.summary"
PREFS_KEY = "notifications"


def _one_of(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(_one_of("kind", KINDS), name="kind"),
        CheckConstraint(_one_of("status", STATUSES), name="status"),
        Index("ix_notifications_status_created_at", "status", "created_at"),
    )
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    rule: Mapped[str] = mapped_column(String(100))
    dedupe_key: Mapped[str] = mapped_column(String(300), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(String(500))
    tag: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))
    hold_reason: Mapped[str | None] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


NOTIFICATION_MODELS = (Notification, AppSetting)


# --- rules -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    dedupe_key: str  # same key = never sent twice
    title: str
    body: str
    url: str  # deep link inside the PWA
    kind: NotificationKind = "info"
    tag: str | None = None  # a newer push with the same tag replaces the older; default: rule


@dataclass(frozen=True)
class RuleContext:
    now: datetime  # timezone-aware
    today: date  # the owner's date
    # Rules read through feature services with their own session, never the pipeline's.
    sessionmaker: async_sessionmaker[AsyncSession]
    event: Event | None = None  # the triggering event, for event rules


class Rule(Protocol):
    name: str  # unique, e.g. "tasks.due_tomorrow"
    label: str  # shown next to its switch in Settings
    schedule: str | None  # crontab in the owner's timezone, or None
    events: frozenset[str]  # event types that trigger evaluate()

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]: ...


# --- preferences -----------------------------------------------------------------------------


class NotificationPrefs(BaseModel):
    """Quiet hours (start == end turns them off) and the rules the owner switched off."""

    quiet_start: time = time(21, 30)
    quiet_end: time = time(7, 30)
    disabled_rules: list[str] = []

    def enabled(self, rule: str) -> bool:
        return rule not in self.disabled_rules

    def quiet_at(self, now: datetime) -> bool:
        local = now.astimezone(owner_tz()).time()
        start, end = self.quiet_start, self.quiet_end
        if start == end:
            return False
        if start < end:
            return start <= local < end
        return local >= start or local < end  # across midnight


async def load_prefs(session: AsyncSession) -> NotificationPrefs:
    return await load_setting(session, PREFS_KEY, NotificationPrefs)


async def save_prefs(session: AsyncSession, prefs: NotificationPrefs) -> None:
    await save_setting(session, PREFS_KEY, prefs)


# --- the pipeline ----------------------------------------------------------------------------


def _owner_midnight(now: datetime) -> datetime:
    return datetime.combine(owner_today(now), time(0), tzinfo=owner_tz()).astimezone(UTC)


async def info_pushes_today(session: AsyncSession, now: datetime) -> int:
    """Info pushes queued or sent since the owner's midnight (the daily limit's count)."""
    count = await session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.kind == "info",
            Notification.status.in_(("queued", "sent")),
            Notification.created_at >= _owner_midnight(now),
        )
    )
    return count or 0


async def _release(session: AsyncSession, notification: Notification) -> None:
    notification.status = "queued"
    notification.hold_reason = None
    await session.flush()
    await emit(
        session,
        READY_EVENT,
        entity_type="notification",
        entity_id=notification.id,
        payload={"notification_id": notification.id, "rule": notification.rule},
    )


async def submit(
    session: AsyncSession,
    rule: str,
    candidate: Candidate,
    *,
    now: datetime,
    prefs: NotificationPrefs,
) -> Notification | None:
    """Run one candidate through the pipeline. None if its dedupe key was seen before."""
    new_id = await session.scalar(
        insert(Notification)
        .values(
            rule=rule,
            dedupe_key=candidate.dedupe_key,
            kind=candidate.kind,
            title=candidate.title[:200],
            body=candidate.body,
            url=candidate.url,
            tag=candidate.tag or rule,
            status="pending",
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=[Notification.dedupe_key])
        .returning(Notification.id)
    )
    if new_id is None:
        return None
    notification = await session.get(Notification, new_id)
    assert notification is not None
    if not prefs.enabled(rule):
        notification.status = "suppressed"
    elif prefs.quiet_at(now):
        notification.hold_reason = "quiet_hours"
    elif candidate.kind == "info" and await info_pushes_today(session, now) >= DAILY_INFO_LIMIT:
        notification.hold_reason = "daily_limit"
    else:
        await _release(session, notification)
    await session.flush()
    return notification


def _summary(held: Sequence[Notification]) -> Candidate:
    approvals = [item for item in held if item.kind == "approval"]
    titles = "; ".join(item.title for item in held)
    urls = {item.url for item in held}
    if approvals:
        url = "/approvals"
    elif len(urls) == 1:
        url = held[0].url
    else:
        url = "/today"
    return Candidate(
        dedupe_key=f"summary:{held[0].id}-{held[-1].id}",
        title=f"{len(held)} notifications from quiet hours",
        body=titles if len(titles) <= 240 else f"{titles[:239]}…",
        url=url,
        kind="approval" if approvals else "info",
        tag=SUMMARY_RULE,
    )


async def flush_quiet_hours(
    session: AsyncSession, *, now: datetime, prefs: NotificationPrefs
) -> Notification | None:
    """After quiet hours, send what they held: a lone item as itself, several as one summary.
    Returns the notification that was queued, if any."""
    if prefs.quiet_at(now):
        return None
    held = list(
        await session.scalars(
            select(Notification)
            .where(Notification.status == "pending", Notification.hold_reason == "quiet_hours")
            .order_by(Notification.id)
            .with_for_update()
        )
    )
    if not held:
        return None
    if len(held) == 1:
        await _release(session, held[0])
        return held[0]
    candidate = _summary(held)
    for item in held:
        item.status = "summarized"
        item.hold_reason = None
    summary = Notification(
        rule=SUMMARY_RULE,
        dedupe_key=candidate.dedupe_key,
        kind=candidate.kind,
        title=candidate.title,
        body=candidate.body,
        url=candidate.url,
        tag=candidate.tag or SUMMARY_RULE,
        status="pending",
        created_at=now,
    )
    session.add(summary)
    await session.flush()
    await _release(session, summary)
    return summary


async def record_direct(
    session: AsyncSession, rule: str, candidate: Candidate, *, now: datetime
) -> Notification:
    """A push sent right away, outside the pipeline (the test push). Kept in the history."""
    notification = Notification(
        rule=rule,
        dedupe_key=f"{candidate.dedupe_key}:{uuid4()}",
        kind=candidate.kind,
        title=candidate.title,
        body=candidate.body,
        url=candidate.url,
        tag=candidate.tag or rule,
        status="queued",
        created_at=now,
    )
    session.add(notification)
    await session.flush()
    return notification


async def queue_now(
    session: AsyncSession, rule: str, candidate: Candidate, *, now: datetime
) -> Notification:
    """Send a push the owner asked for right now ("Send briefing now"): no dedupe, quiet
    hours or daily limit, but announced like any other, so the push feature sends it."""
    notification = await record_direct(session, rule, candidate, now=now)
    await _release(session, notification)
    return notification


async def held_for_briefing(session: AsyncSession) -> list[Notification]:
    """Info pushes the daily limit held back, oldest first. The morning briefing lists them."""
    rows = await session.scalars(
        select(Notification)
        .where(Notification.status == "pending", Notification.hold_reason == "daily_limit")
        .order_by(Notification.id)
    )
    return list(rows)


async def mark_in_briefing(session: AsyncSession, ids: Collection[int]) -> None:
    """These held pushes went out in the briefing (status summarized; the hold reason stays
    `daily_limit`, so the history can say "Sent in the briefing")."""
    if not ids:
        return
    await session.execute(
        update(Notification)
        .where(Notification.id.in_(ids), Notification.status == "pending")
        .values(status="summarized")
    )


async def get_notification(session: AsyncSession, notification_id: int) -> Notification | None:
    return await session.get(Notification, notification_id, with_for_update=True)


def mark_sent(notification: Notification, *, now: datetime) -> None:
    notification.status = "sent"
    notification.sent_at = now
    notification.error = None


def mark_failed(notification: Notification, error: str) -> None:
    notification.status = "failed"
    notification.error = error[:1000]


async def read_prefs(session: AsyncSession) -> NotificationPrefs:
    async with session.begin():
        return await load_prefs(session)


async def change_prefs(
    session: AsyncSession,
    *,
    quiet_start: time | None = None,
    quiet_end: time | None = None,
    rules: Mapping[str, bool] | None = None,
    known_rules: Collection[str] = (),
) -> NotificationPrefs:
    """Change quiet hours and switch rules on or off. Unknown rule names are refused."""
    if unknown := sorted(set(rules or {}) - set(known_rules)):
        raise Invalid(f"Unknown notification rule: {', '.join(unknown)}", code="unknown_rule")
    async with session.begin():
        prefs = await load_prefs(session)
        disabled = set(prefs.disabled_rules)
        for name, enabled in (rules or {}).items():
            if enabled:
                disabled.discard(name)
            else:
                disabled.add(name)
        prefs = NotificationPrefs(
            quiet_start=prefs.quiet_start if quiet_start is None else quiet_start,
            quiet_end=prefs.quiet_end if quiet_end is None else quiet_end,
            disabled_rules=sorted(disabled),
        )
        await save_prefs(session, prefs)
        return prefs


async def list_recent(session: AsyncSession, *, limit: int = 20) -> list[Notification]:
    async with session.begin():
        rows = await session.scalars(
            select(Notification).order_by(Notification.id.desc()).limit(limit)
        )
        return list(rows)


# --- running rules (the worker) --------------------------------------------------------------


def _context(
    sessionmaker: async_sessionmaker[AsyncSession], now: datetime, event: Event | None = None
) -> RuleContext:
    return RuleContext(now=now, today=owner_today(now), sessionmaker=sessionmaker, event=event)


async def run_rule(
    sessionmaker: async_sessionmaker[AsyncSession], rule: Rule, *, now: datetime
) -> list[Notification]:
    """Evaluate a scheduled rule and submit what it found. Returns the new notifications."""
    candidates = await rule.evaluate(_context(sessionmaker, now))
    created: list[Notification] = []
    async with sessionmaker() as session, session.begin():
        prefs = await load_prefs(session)
        for candidate in candidates:
            if found := await submit(session, rule.name, candidate, now=now, prefs=prefs):
                created.append(found)
    return created


def rule_subscriptions(
    rules: Sequence[Rule],
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    clock: Callable[[], datetime] = now_utc,
) -> list[Subscription]:
    """One durable event subscription per event rule. A rule's notifications commit
    together with the subscription's cursor, so an event is never notified twice."""

    def handler_for(rule: Rule) -> Callable[[AsyncSession, Event], Any]:
        async def handle(session: AsyncSession, event: Event) -> None:
            now = clock()
            candidates = await rule.evaluate(_context(sessionmaker, now, event))
            prefs = await load_prefs(session)
            for candidate in candidates:
                await submit(session, rule.name, candidate, now=now, prefs=prefs)

        return handle

    return [
        Subscription(name=f"rule:{rule.name}", event_types=rule.events, handler=handler_for(rule))
        for rule in rules
        if rule.events
    ]


async def flush_held(
    sessionmaker: async_sessionmaker[AsyncSession], *, now: datetime
) -> Notification | None:
    async with sessionmaker() as session, session.begin():
        return await flush_quiet_hours(session, now=now, prefs=await load_prefs(session))
