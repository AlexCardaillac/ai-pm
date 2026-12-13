import json
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import dispatch
from app.core.notifications import Candidate, Notification, NotificationPrefs, submit
from app.db import get_sessionmaker
from app.features.push import feature, sender, service
from app.features.push.models import PushSubscription
from app.features.push.schemas import SubscriptionIn
from app.features.push.sender import SendOutcome, WebPushSender, use_sender
from app.features.push.tests.conftest import FakeSender, endpoint, subscription_json

NOW = datetime(2026, 12, 8, 1, 0, tzinfo=UTC)  # 12:00 in Sydney: not quiet hours


async def add(session: AsyncSession, n: int) -> None:
    await service.subscribe(
        session, SubscriptionIn.model_validate(subscription_json(n)), user_agent="UA"
    )


async def rows(session: AsyncSession) -> list[PushSubscription]:
    async with session.begin():
        return list(await session.scalars(select(PushSubscription).order_by(PushSubscription.id)))


async def notification(session: AsyncSession, *, kind: str = "info") -> Notification:
    async with session.begin():
        found = await submit(
            session,
            "test.rule",
            Candidate("k", "Due tomorrow", "Make figures", "/today", kind=kind),  # type: ignore[arg-type]
            now=NOW,
            prefs=NotificationPrefs(),
        )
    assert found is not None
    return found


async def test_subscribing_twice_refreshes_the_same_row(session: AsyncSession) -> None:
    await add(session, 1)
    changed = subscription_json(1) | {"keys": {"p256dh": "new", "auth": "new-auth"}}
    await service.subscribe(session, SubscriptionIn.model_validate(changed), user_agent="UA 2")
    [row] = await rows(session)
    assert (row.p256dh, row.auth, row.user_agent) == ("new", "new-auth", "UA 2")


async def test_unsubscribe_is_idempotent(session: AsyncSession) -> None:
    await add(session, 1)
    await service.unsubscribe(session, endpoint(1))
    await service.unsubscribe(session, endpoint(1))
    assert await rows(session) == []


async def test_deliver_records_each_outcome(session: AsyncSession) -> None:
    for n in (1, 2, 3):
        await add(session, n)
    fake = FakeSender(
        outcomes={
            endpoint(2): SendOutcome(ok=False, gone=True, error="HTTP 410"),
            endpoint(3): SendOutcome(ok=False, error="HTTP 500: boom"),
        }
    )
    item = await notification(session, kind="approval")
    async with session.begin():
        item = await session.merge(item)
        result = await service.deliver(session, item, fake, now=NOW)
    assert (result.sent, result.failed, result.removed) == (1, 1, 1)
    assert item.status == "sent"
    remaining = {row.endpoint: row for row in await rows(session)}
    assert set(remaining) == {endpoint(1), endpoint(3)}  # the 410 one is gone
    assert remaining[endpoint(1)].last_success_at == NOW
    assert remaining[endpoint(3)].failure_count == 1
    _, message = fake.sent[0]
    assert json.loads(message.payload()) == {
        "title": "Due tomorrow",
        "body": "Make figures",
        "url": "/today",
        "tag": "test.rule",
    }
    assert message.ttl == 6 * 3600  # approvals live 6 hours


async def test_deliver_with_no_device_fails_the_notification(session: AsyncSession) -> None:
    item = await notification(session)
    async with session.begin():
        item = await session.merge(item)
        result = await service.deliver(session, item, FakeSender(), now=NOW)
    assert result.sent == 0
    assert (item.status, item.error) == ("failed", service.NO_DEVICE)


async def test_the_ready_event_is_pushed_once(session: AsyncSession) -> None:
    [subscription] = feature.subscriptions()
    sessionmaker = get_sessionmaker()
    await dispatch(sessionmaker, subscription)  # start the cursor at the head
    await add(session, 1)
    item = await notification(session)
    fake = FakeSender()
    with use_sender(fake):
        assert await dispatch(sessionmaker, subscription) == 1
        assert await dispatch(sessionmaker, subscription) == 0
    assert len(fake.sent) == 1
    async with session.begin():
        stored = await session.get(Notification, item.id, populate_existing=True)
        assert stored is not None and stored.status == "sent"


async def test_without_vapid_keys_the_notification_fails_with_the_reason(
    session: AsyncSession,
) -> None:
    [subscription] = feature.subscriptions()
    sessionmaker = get_sessionmaker()
    await dispatch(sessionmaker, subscription)
    item = await notification(session)
    assert await dispatch(sessionmaker, subscription) == 1
    async with session.begin():
        stored = await session.get(Notification, item.id, populate_existing=True)
        assert stored is not None
        assert stored.status == "failed"
        assert "VAPID" in (stored.error or "")


@pytest.mark.parametrize(("status", "gone"), [(404, True), (410, True), (429, False), (500, False)])
async def test_web_push_errors_map_to_outcomes(
    monkeypatch: pytest.MonkeyPatch, status: int, gone: bool
) -> None:
    class Response:
        status_code = status
        text = "no"

    async def fail(**_: Any) -> None:
        raise sender.WebPushException("Push failed", response=Response())

    monkeypatch.setattr(sender, "webpush_async", fail)
    outcome = await WebPushSender("key", "mailto:x@example.test").send(
        sender.Target("https://e", "p", "a"),
        sender.PushMessage("t", "b", "/", "tag", 60),
    )
    assert (outcome.ok, outcome.gone) == (False, gone)
    assert outcome.error is not None and str(status) in outcome.error
