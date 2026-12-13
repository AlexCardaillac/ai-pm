"""The notification pipeline: dedupe, rule switches, quiet hours, the daily limit, and running
rules on a schedule or from events. Times are the owner's (Australia/Sydney in tests)."""

from dataclasses import dataclass, field
from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import Event, dispatch, emit
from app.core.features import Feature, FeatureError, all_rules
from app.core.notifications import (
    DAILY_INFO_LIMIT,
    READY_EVENT,
    Candidate,
    Notification,
    NotificationPrefs,
    RuleContext,
    flush_quiet_hours,
    load_prefs,
    rule_subscriptions,
    run_rule,
    save_prefs,
    submit,
)
from app.db import get_sessionmaker

SYDNEY = ZoneInfo("Australia/Sydney")


def at(hour: int, minute: int = 0, *, day: int = 8) -> datetime:
    """A wall-clock time in December 2026, Sydney."""
    return datetime(2026, 12, day, hour, minute, tzinfo=SYDNEY)


def candidate(key: str, *, kind: str = "info", url: str = "/today") -> Candidate:
    return Candidate(dedupe_key=key, title=f"Title {key}", body="body", url=url, kind=kind)  # type: ignore[arg-type]


async def statuses(session: AsyncSession) -> list[tuple[str, str, str | None]]:
    async with session.begin():
        rows = await session.execute(
            select(Notification.dedupe_key, Notification.status, Notification.hold_reason).order_by(
                Notification.id
            )
        )
        return [tuple(row) for row in rows.all()]  # type: ignore[misc]


async def ready_events(session: AsyncSession) -> int:
    async with session.begin():
        count = await session.scalar(
            select(func.count()).select_from(Event).where(Event.type == READY_EVENT)
        )
        return count or 0


async def submit_one(
    session: AsyncSession,
    item: Candidate,
    *,
    now: datetime,
    prefs: NotificationPrefs | None = None,
    rule: str = "test.rule",
) -> Notification | None:
    async with session.begin():
        return await submit(session, rule, item, now=now, prefs=prefs or NotificationPrefs())


# --- the pipeline ----------------------------------------------------------------------------


async def test_a_new_candidate_is_queued_and_announced(session: AsyncSession) -> None:
    found = await submit_one(session, candidate("a"), now=at(10))
    assert found is not None
    assert await statuses(session) == [("a", "queued", None)]
    assert await ready_events(session) == 1


async def test_a_repeated_dedupe_key_is_dropped(session: AsyncSession) -> None:
    assert await submit_one(session, candidate("a"), now=at(10)) is not None
    assert await submit_one(session, candidate("a"), now=at(11)) is None
    assert await statuses(session) == [("a", "queued", None)]
    assert await ready_events(session) == 1


async def test_a_switched_off_rule_is_suppressed(session: AsyncSession) -> None:
    prefs = NotificationPrefs(disabled_rules=["test.rule"])
    await submit_one(session, candidate("a"), now=at(10), prefs=prefs)
    await submit_one(session, candidate("b"), now=at(10), prefs=prefs, rule="other.rule")
    assert await statuses(session) == [("a", "suppressed", None), ("b", "queued", None)]
    assert await ready_events(session) == 1


async def test_quiet_hours_hold_everything_then_send_one_summary(session: AsyncSession) -> None:
    await submit_one(session, candidate("a"), now=at(22))
    await submit_one(session, candidate("b", kind="approval", url="/approvals#t"), now=at(23))
    await submit_one(session, candidate("c"), now=at(2, day=9))
    assert [status for _, status, _ in await statuses(session)] == ["pending"] * 3
    assert await ready_events(session) == 0

    async with session.begin():  # still quiet at 07:29
        early = await flush_quiet_hours(session, now=at(7, 29, day=9), prefs=NotificationPrefs())
        assert early is None
    async with session.begin():
        summary = await flush_quiet_hours(session, now=at(7, 30, day=9), prefs=NotificationPrefs())
        assert summary is not None
        assert summary.title == "3 notifications from quiet hours"
        assert summary.body == "Title a; Title b; Title c"
        assert summary.kind == "approval"  # it carries an approval
        assert summary.url == "/approvals"
    assert [s for _, s, _ in await statuses(session)] == [
        "summarized",
        "summarized",
        "summarized",
        "queued",
    ]
    assert await ready_events(session) == 1

    async with session.begin():  # nothing left to flush
        assert await flush_quiet_hours(session, now=at(8, day=9), prefs=NotificationPrefs()) is None


async def test_a_lone_held_push_is_sent_as_itself(session: AsyncSession) -> None:
    await submit_one(session, candidate("a", url="/tasks/3"), now=at(23))
    async with session.begin():
        sent = await flush_quiet_hours(session, now=at(8, day=9), prefs=NotificationPrefs())
        assert sent is not None
        assert sent.dedupe_key == "a"
    assert await statuses(session) == [("a", "queued", None)]


async def test_the_seventh_info_push_of_the_day_is_held(session: AsyncSession) -> None:
    for n in range(DAILY_INFO_LIMIT):
        await submit_one(session, candidate(f"i{n}"), now=at(9, n))
    await submit_one(session, candidate("over"), now=at(12))
    await submit_one(session, candidate("ok", kind="approval"), now=at(12, 1))
    rows = await statuses(session)
    assert rows[DAILY_INFO_LIMIT] == ("over", "pending", "daily_limit")
    assert rows[-1] == ("ok", "queued", None)  # approvals don't count
    # The count starts again at the owner's midnight.
    await submit_one(session, candidate("tomorrow"), now=at(9, day=9))
    assert (await statuses(session))[-1] == ("tomorrow", "queued", None)


@pytest.mark.parametrize(
    ("start", "end", "local", "quiet"),
    [
        (time(21, 30), time(7, 30), time(21, 29), False),
        (time(21, 30), time(7, 30), time(21, 30), True),
        (time(21, 30), time(7, 30), time(0, 0), True),
        (time(21, 30), time(7, 30), time(7, 30), False),
        (time(13, 0), time(14, 0), time(13, 30), True),
        (time(13, 0), time(14, 0), time(14, 0), False),
        (time(8, 0), time(8, 0), time(8, 0), False),  # start == end: off
    ],
)
def test_quiet_hours_window(start: time, end: time, local: time, quiet: bool) -> None:
    prefs = NotificationPrefs(quiet_start=start, quiet_end=end)
    assert prefs.quiet_at(at(local.hour, local.minute)) is quiet


async def test_prefs_default_then_round_trip(session: AsyncSession) -> None:
    async with session.begin():
        assert await load_prefs(session) == NotificationPrefs()
        await save_prefs(session, NotificationPrefs(quiet_end=time(6), disabled_rules=["x"]))
    async with session.begin():
        await save_prefs(session, NotificationPrefs(quiet_end=time(6, 15), disabled_rules=["x"]))
    async with session.begin():
        prefs = await load_prefs(session)
    assert prefs.quiet_end == time(6, 15)
    assert prefs.disabled_rules == ["x"]


# --- running rules ---------------------------------------------------------------------------


@dataclass
class CountingRule:
    """Returns one candidate per day, so evaluating it twice must not notify twice."""

    name: str = "test.daily"
    label: str = "Daily test"
    schedule: str | None = "0 17 * * *"
    events: frozenset[str] = frozenset()
    seen: list[RuleContext] = field(default_factory=list[RuleContext])

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]:
        self.seen.append(ctx)
        if ctx.event is not None:
            return [candidate(f"event:{ctx.event.entity_id}")]
        return [candidate(f"daily:{ctx.today}")]


async def test_evaluating_a_rule_twice_sends_one_push(session: AsyncSession) -> None:
    rule = CountingRule()
    first = await run_rule(get_sessionmaker(), rule, now=at(17))
    second = await run_rule(get_sessionmaker(), rule, now=at(17, 5))
    assert [n.dedupe_key for n in first] == ["daily:2026-12-08"]
    assert second == []
    assert await ready_events(session) == 1
    assert rule.seen[0].today == at(17).date()


async def test_an_event_rule_notifies_once_per_event(session: AsyncSession) -> None:
    rule = CountingRule(name="test.events", schedule=None, events=frozenset({"thing.happened"}))
    [subscription] = rule_subscriptions([rule], get_sessionmaker(), clock=lambda: at(10))
    sessionmaker = get_sessionmaker()
    await dispatch(sessionmaker, subscription)  # a new subscription starts at the head

    async with session.begin():
        await emit(session, "thing.happened", entity_type="thing", entity_id=7)
    assert await dispatch(sessionmaker, subscription) == 1
    assert await dispatch(sessionmaker, subscription) == 0
    assert await statuses(session) == [("event:7", "queued", None)]
    assert rule.seen[0].event is not None


async def test_scheduled_only_rules_get_no_subscription() -> None:
    assert rule_subscriptions([CountingRule()], get_sessionmaker()) == []


def test_rule_names_must_be_unique() -> None:
    one = Feature(name="one", rules=(CountingRule(),))
    two = Feature(name="two", rules=(CountingRule(),))
    assert [rule.name for rule in all_rules([one])] == ["test.daily"]
    with pytest.raises(FeatureError, match=r"test\.daily"):
        all_rules([one, two])
