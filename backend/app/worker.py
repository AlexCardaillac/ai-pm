"""Background worker: `python -m app.worker` (the `worker` compose service).

One APScheduler process, separate from the API:

- every few seconds, deliver new events to the durable subscribers: the event rules
  (task.unblocked, approval.requested, ...) and the features' subscribers (push sends
  `notification.ready`), in that order, so a new approval is pushed within one tick;
- each scheduled rule on its crontab, in the owner's timezone;
- every minute, send what quiet hours held once they are over.
"""

import asyncio
import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.core.clock import now_utc
from app.core.events import Subscription, dispatch
from app.core.features import Feature, all_rules, load_features
from app.core.notifications import Rule, flush_held, rule_subscriptions, run_rule
from app.db import get_sessionmaker, run_async

log = logging.getLogger("app.worker")

EVENT_POLL_SECONDS = 5


async def deliver_events(
    sessionmaker: async_sessionmaker[AsyncSession], subscriptions: list[Subscription]
) -> int:
    """Run every subscription once. One failing subscriber doesn't hold up the others; its
    cursor stays put and the event is retried on the next tick."""
    total = 0
    for subscription in subscriptions:
        try:
            total += await dispatch(sessionmaker, subscription)
        except Exception:
            log.exception("Subscriber %s failed; retrying next tick", subscription.name)
    return total


async def run_scheduled_rule(sessionmaker: async_sessionmaker[AsyncSession], rule: Rule) -> None:
    created = await run_rule(sessionmaker, rule, now=now_utc())
    if created:
        log.info("%s: %d new notification(s)", rule.name, len(created))


async def flush_quiet_hours(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    if sent := await flush_held(sessionmaker, now=now_utc()):
        log.info("Quiet hours over: queued %r", sent.title)


def build_scheduler(
    features: list[Feature], sessionmaker: async_sessionmaker[AsyncSession], timezone: ZoneInfo
) -> AsyncIOScheduler:
    rules = all_rules(features)
    subscriptions = [
        *rule_subscriptions(rules, sessionmaker),
        *(subscription for feature in features for subscription in feature.subscriptions()),
    ]
    scheduler = AsyncIOScheduler(timezone=timezone)
    once = {"max_instances": 1, "coalesce": True}
    scheduler.add_job(
        deliver_events,
        "interval",
        seconds=EVENT_POLL_SECONDS,
        args=[sessionmaker, subscriptions],
        id="events",
        **once,
    )
    for rule in rules:
        if rule.schedule:
            scheduler.add_job(
                run_scheduled_rule,
                CronTrigger.from_crontab(rule.schedule, timezone=timezone),
                args=[sessionmaker, rule],
                id=f"rule:{rule.name}",
                misfire_grace_time=300,
                **once,
            )
    scheduler.add_job(
        flush_quiet_hours, "interval", minutes=1, args=[sessionmaker], id="quiet_hours", **once
    )
    return scheduler


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    features = load_features(settings.feature_names)
    scheduler = build_scheduler(features, get_sessionmaker(), ZoneInfo(settings.timezone))
    scheduler.start()
    log.info("Worker started: %s", ", ".join(job.id for job in scheduler.get_jobs()))
    try:
        await asyncio.Event().wait()  # until the process is stopped
    finally:
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    run_async(main())
