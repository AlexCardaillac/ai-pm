import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import (
    Event,
    EventHandler,
    SubscriberCursor,
    Subscription,
    dispatch,
    emit,
    list_entity_events,
)
from app.db import get_sessionmaker


async def _emit(session: AsyncSession, event_type: str, entity_id: int = 1) -> int:
    async with session.begin():
        event = await emit(
            session, event_type, entity_type="task", entity_id=entity_id, payload={"n": entity_id}
        )
    return event.id


def _recorder() -> tuple[list[tuple[str, int]], EventHandler]:
    seen: list[tuple[str, int]] = []

    async def handler(_: AsyncSession, event: Event) -> None:
        seen.append((event.type, event.id))

    return seen, handler


def _subscription(handler: EventHandler, *types: str) -> Subscription:
    return Subscription(name="test.recorder", event_types=frozenset(types), handler=handler)


async def _cursor(session: AsyncSession, name: str) -> int | None:
    async with session.begin():
        return await session.scalar(
            select(SubscriberCursor.last_event_id).where(SubscriberCursor.subscriber == name)
        )


async def test_emit_is_part_of_the_callers_transaction(session: AsyncSession) -> None:
    with pytest.raises(RuntimeError):
        async with session.begin():
            await emit(session, "task.created", entity_type="task", entity_id=1, payload={})
            raise RuntimeError("roll back the change")

    async with session.begin():
        assert await session.scalar(select(func.count()).select_from(Event)) == 0


async def test_emit_stores_type_entity_and_payload(session: AsyncSession) -> None:
    event_id = await _emit(session, "task.created", entity_id=7)

    async with session.begin():
        event = await session.get_one(Event, event_id)
        assert (event.type, event.entity_type, event.entity_id) == ("task.created", "task", "7")
        assert event.payload == {"n": 7}
        assert event.occurred_at.tzinfo is not None


async def test_new_subscriber_starts_at_the_latest_event(session: AsyncSession) -> None:
    head = await _emit(session, "task.created")
    seen, handler = _recorder()
    sub = _subscription(handler, "task.created")

    assert await dispatch(get_sessionmaker(), sub) == 0
    assert seen == []
    assert await _cursor(session, sub.name) == head


async def test_delivers_new_events_of_subscribed_types_in_order(session: AsyncSession) -> None:
    seen, handler = _recorder()
    sub = _subscription(handler, "task.created", "task.completed")
    await dispatch(get_sessionmaker(), sub)  # registers the cursor at the head

    first = await _emit(session, "task.created", 1)
    await _emit(session, "task.updated", 1)  # not subscribed
    third = await _emit(session, "task.completed", 1)

    assert await dispatch(get_sessionmaker(), sub) == 2
    assert seen == [("task.created", first), ("task.completed", third)]
    assert await _cursor(session, sub.name) == third
    # Nothing new: a second run delivers nothing.
    assert await dispatch(get_sessionmaker(), sub) == 0
    assert len(seen) == 2


async def test_failed_handler_keeps_the_cursor_and_is_retried(session: AsyncSession) -> None:
    calls: list[int] = []
    fail_on: set[int] = set()

    async def flaky(_: AsyncSession, event: Event) -> None:
        calls.append(event.id)
        if event.id in fail_on:
            raise RuntimeError("push service down")

    sub = _subscription(flaky, "task.created")
    await dispatch(get_sessionmaker(), sub)
    first = await _emit(session, "task.created", 1)
    second = await _emit(session, "task.created", 2)
    fail_on.add(second)

    with pytest.raises(RuntimeError):
        await dispatch(get_sessionmaker(), sub)
    assert await _cursor(session, sub.name) == first  # first succeeded, second did not

    fail_on.clear()
    assert await dispatch(get_sessionmaker(), sub) == 1
    assert calls == [first, second, second]  # at least once: the failed event is redelivered
    assert await _cursor(session, sub.name) == second


async def test_handler_writes_commit_or_roll_back_with_the_cursor(session: AsyncSession) -> None:
    should_fail = True

    async def handler(db: AsyncSession, event: Event) -> None:
        await emit(db, "derived.event", entity_type="task", entity_id=event.entity_id, payload={})
        if should_fail:
            raise RuntimeError("after writing")

    sub = _subscription(handler, "task.created")
    await dispatch(get_sessionmaker(), sub)
    await _emit(session, "task.created", 1)

    with pytest.raises(RuntimeError):
        await dispatch(get_sessionmaker(), sub)
    derived = select(func.count()).select_from(Event).where(Event.type == "derived.event")
    async with session.begin():
        assert await session.scalar(derived) == 0

    should_fail = False
    await dispatch(get_sessionmaker(), sub)
    async with session.begin():
        assert await session.scalar(derived) == 1


async def test_each_subscriber_has_its_own_cursor(session: AsyncSession) -> None:
    seen, handler = _recorder()
    sub_a = Subscription(name="a", event_types=frozenset({"task.created"}), handler=handler)
    sub_b = Subscription(name="b", event_types=frozenset({"task.created"}), handler=handler)
    await dispatch(get_sessionmaker(), sub_a)
    await dispatch(get_sessionmaker(), sub_b)
    event_id = await _emit(session, "task.created")

    assert await dispatch(get_sessionmaker(), sub_a) == 1
    assert await dispatch(get_sessionmaker(), sub_a) == 0  # a's cursor moved...
    assert await dispatch(get_sessionmaker(), sub_b) == 1  # ...b's did not
    assert seen == [("task.created", event_id), ("task.created", event_id)]


async def test_list_entity_events_is_newest_first_for_that_entity_only(
    session: AsyncSession,
) -> None:
    async with session.begin():
        await emit(session, "thing.created", entity_type="thing", entity_id=1)
        await emit(session, "thing.created", entity_type="thing", entity_id=2)
        await emit(session, "thing.updated", entity_type="thing", entity_id=1)
        await emit(session, "other.created", entity_type="other", entity_id=1)

    async with session.begin():
        events = await list_entity_events(session, "thing", 1)
        limited = await list_entity_events(session, "thing", 1, limit=1)

    assert [e.type for e in events] == ["thing.updated", "thing.created"]
    assert [e.type for e in limited] == ["thing.updated"]
