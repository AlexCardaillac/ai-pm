"""Append-only event log (outbox pattern) and the durable dispatcher.

- `emit()` writes an event in the caller's transaction, so the event exists exactly when
  the change it describes was committed. The table doubles as the audit log.
- `dispatch()` delivers events to one subscription at least once. Each event is handled in
  its own transaction together with the subscriber's cursor, so a handler's database writes
  and the cursor move commit or roll back together. External effects (a push) can repeat
  after a crash, so handlers must be idempotent.

Event names are a public contract between features: add new ones, never rename or repurpose.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Identity, Index, String, func, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# Transaction-scoped advisory lock taken by every emit(). Writers that emit events are
# serialized, so event ids commit in increasing order and the dispatcher can never skip an
# event whose transaction committed after a later id was already read. Cheap for one user.
EVENT_LOCK_KEY = 0x4149504D_0001


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_entity", "entity_type", "entity_id"),
        Index("ix_events_type_id", "type", "id"),
    )
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    type: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SubscriberCursor(Base):
    """Each durable subscription's position in `events`."""

    __tablename__ = "subscriber_cursors"

    subscriber: Mapped[str] = mapped_column(String(200), primary_key=True)
    last_event_id: Mapped[int] = mapped_column(BigInteger)


EVENT_MODELS = (Event, SubscriberCursor)

type EventHandler = Callable[[AsyncSession, Event], Awaitable[None]]


async def emit(
    session: AsyncSession,
    event_type: str,
    *,
    entity_type: str,
    entity_id: str | int | None,
    payload: Mapping[str, Any] | None = None,
) -> Event:
    """Record an event in the current transaction. `payload` must be JSON-serializable."""
    await session.execute(select(func.pg_advisory_xact_lock(EVENT_LOCK_KEY)))
    event = Event(
        type=event_type,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        payload=dict(payload or {}),
    )
    session.add(event)
    await session.flush()
    return event


async def list_entity_events(
    session: AsyncSession, entity_type: str, entity_id: str | int, *, limit: int = 100
) -> list[Event]:
    """One entity's events, newest first. Features use it to show an item's history."""
    rows = await session.scalars(
        select(Event)
        .where(Event.entity_type == entity_type, Event.entity_id == str(entity_id))
        .order_by(Event.id.desc())
        .limit(limit)
    )
    return list(rows)


async def list_events(session: AsyncSession, event_type: str, *, since: datetime) -> list[Event]:
    """Events of one type at or after `since`, oldest first (e.g. today's usage totals)."""
    rows = await session.scalars(
        select(Event).where(Event.type == event_type, Event.occurred_at >= since).order_by(Event.id)
    )
    return list(rows)


@dataclass(frozen=True)
class Subscription:
    """A durable subscriber: one handler, its event types, and a unique cursor name."""

    name: str
    event_types: frozenset[str]
    handler: EventHandler


async def dispatch(
    sessionmaker: async_sessionmaker[AsyncSession],
    subscription: Subscription,
    *,
    max_events: int = 100,
) -> int:
    """Deliver up to `max_events` new events to one subscription; return how many.

    A subscription seen for the first time starts at the latest event, so adding a
    subscriber never replays history. A handler exception propagates; the cursor stays
    on the last event that succeeded, and the failed event is delivered again next time.
    """
    delivered = 0
    async with sessionmaker() as session:
        while delivered < max_events:
            async with session.begin():
                cursor = await session.scalar(
                    select(SubscriberCursor)
                    .where(SubscriberCursor.subscriber == subscription.name)
                    .with_for_update()
                )
                if cursor is None:
                    head = select(func.coalesce(func.max(Event.id), 0)).scalar_subquery()
                    await session.execute(
                        insert(SubscriberCursor)
                        .values(subscriber=subscription.name, last_event_id=head)
                        .on_conflict_do_nothing(index_elements=[SubscriberCursor.subscriber])
                    )
                    return delivered
                event = await session.scalar(
                    select(Event)
                    .where(
                        Event.id > cursor.last_event_id,
                        Event.type.in_(subscription.event_types),
                    )
                    .order_by(Event.id)
                    .limit(1)
                )
                if event is None:
                    return delivered
                await subscription.handler(session, event)
                cursor.last_event_id = event.id
            delivered += 1
    return delivered


async def dispatch_all(
    sessionmaker: async_sessionmaker[AsyncSession], subscriptions: list[Subscription]
) -> int:
    """Run every subscription once (the worker calls this on a schedule from M4)."""
    total = 0
    for subscription in subscriptions:
        total += await dispatch(sessionmaker, subscription)
    return total
