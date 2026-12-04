"""Push subscriptions and delivery.

`deliver` and `on_notification_ready` run inside the caller's transaction (the event
dispatcher's); the other public functions are one transaction each.
"""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_utc
from app.core.errors import Conflict
from app.core.events import Event
from app.core.notifications import (
    Candidate,
    Notification,
    get_notification,
    mark_failed,
    mark_sent,
    record_direct,
)
from app.features.push.models import PushSubscription
from app.features.push.schemas import PushResult, SubscriptionIn, SubscriptionOut
from app.features.push.sender import (
    TTL_SECONDS,
    PushMessage,
    PushNotConfigured,
    PushSender,
    Target,
    get_sender,
)

NO_DEVICE = "No device has push turned on"
TEST_RULE = "push.test"


def _out(row: PushSubscription) -> SubscriptionOut:
    return SubscriptionOut(
        id=row.id,
        user_agent=row.user_agent,
        created_at=row.created_at,
        last_success_at=row.last_success_at,
    )


async def subscribe(
    session: AsyncSession, data: SubscriptionIn, *, user_agent: str
) -> SubscriptionOut:
    """Add this browser, or refresh its keys if the endpoint is already known."""
    values = {
        "endpoint": data.endpoint,
        "p256dh": data.keys.p256dh,
        "auth": data.keys.auth,
        "user_agent": user_agent[:500],
    }
    async with session.begin():
        row_id = await session.scalar(
            insert(PushSubscription)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[PushSubscription.endpoint],
                set_={**values, "failure_count": 0},
            )
            .returning(PushSubscription.id)
        )
        row = await session.get(PushSubscription, row_id, populate_existing=True)
        assert row is not None
        return _out(row)


async def unsubscribe(session: AsyncSession, endpoint: str) -> None:
    """Forget a browser. Unknown endpoints are ignored (already gone)."""
    async with session.begin():
        await session.execute(delete(PushSubscription).where(PushSubscription.endpoint == endpoint))


async def list_subscriptions(session: AsyncSession) -> list[SubscriptionOut]:
    async with session.begin():
        rows = await session.scalars(select(PushSubscription).order_by(PushSubscription.id))
        return [_out(row) for row in rows]


async def deliver(
    session: AsyncSession, notification: Notification, sender: PushSender, *, now: datetime
) -> PushResult:
    """Send one notification to every subscribed browser and record the outcome on it.
    Expired subscriptions (404/410) are deleted."""
    message = PushMessage(
        title=notification.title,
        body=notification.body,
        url=notification.url,
        tag=notification.tag,
        ttl=TTL_SECONDS.get(notification.kind, TTL_SECONDS["info"]),
    )
    subscriptions = list(
        await session.scalars(select(PushSubscription).order_by(PushSubscription.id))
    )
    sent = failed = removed = 0
    errors: list[str] = []
    for subscription in subscriptions:
        target = Target(subscription.endpoint, subscription.p256dh, subscription.auth)
        outcome = await sender.send(target, message)
        if outcome.ok:
            sent += 1
            subscription.last_success_at = now
            subscription.failure_count = 0
        elif outcome.gone:
            removed += 1
            await session.delete(subscription)
        else:
            failed += 1
            subscription.failure_count += 1
            errors.append(outcome.error or "unknown error")
    if sent:
        mark_sent(notification, now=now)
    elif not subscriptions:
        mark_failed(notification, NO_DEVICE)
    else:
        mark_failed(notification, "; ".join(errors) or "Every subscription had expired")
    await session.flush()
    return PushResult(sent=sent, failed=failed, removed=removed)


async def send_test(session: AsyncSession, sender: PushSender) -> PushResult:
    """Send a test push now, skipping quiet hours and the daily limit. Kept in the history."""
    async with session.begin():
        if await session.scalar(select(PushSubscription.id).limit(1)) is None:
            raise Conflict(f"{NO_DEVICE}. Tap Enable push first.", code="no_push_subscription")
        now = now_utc()
        notification = await record_direct(
            session,
            TEST_RULE,
            Candidate(
                dedupe_key="test",
                title="Test push from AI PM",
                body="Push works on this device.",
                url="/settings",
            ),
            now=now,
        )
        return await deliver(session, notification, sender, now=now)


async def on_notification_ready(session: AsyncSession, event: Event) -> None:
    """Subscriber for `notification.ready`: push it. Already handled = nothing to do, so a
    redelivered event doesn't send twice unless the crash came between send and commit."""
    notification = await get_notification(session, int(event.payload["notification_id"]))
    if notification is None or notification.status != "queued":
        return
    try:
        sender = get_sender()
    except PushNotConfigured as exc:
        mark_failed(notification, exc.message)
        return
    await deliver(session, notification, sender, now=now_utc())
