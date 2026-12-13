"""`python -m app.notify`: the deploy script's push, through the normal pipeline."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import DEV_VERSION, _version
from app.core.events import Event
from app.core.notifications import READY_EVENT, Notification
from app.db import get_sessionmaker
from app.notify import SYSTEM_RULE, notify, run

SYDNEY = ZoneInfo("Australia/Sydney")
MORNING = datetime(2026, 12, 14, 10, tzinfo=SYDNEY)
NIGHT = datetime(2026, 12, 14, 23, tzinfo=SYDNEY)


async def test_a_push_is_queued_for_the_worker(session: AsyncSession) -> None:
    sent = await notify(
        get_sessionmaker(), key="deploy:v1.2.3", title="Deployed v1.2.3", body="OK", now=MORNING
    )

    assert sent is not None
    assert (sent.rule, sent.status, sent.url) == (SYSTEM_RULE, "queued", "/settings")
    ready = await session.scalar(select(func.count()).where(Event.type == READY_EVENT))
    assert ready == 1


async def test_the_same_key_is_sent_once(session: AsyncSession) -> None:
    sessionmaker = get_sessionmaker()
    await notify(sessionmaker, key="deploy:v1", title="t", body="b", now=MORNING)

    assert await notify(sessionmaker, key="deploy:v1", title="t", body="b", now=MORNING) is None
    assert await session.scalar(select(func.count()).select_from(Notification)) == 1


async def test_quiet_hours_hold_it(session: AsyncSession) -> None:
    held = await notify(get_sessionmaker(), key="deploy:v2", title="t", body="b", now=NIGHT)

    assert held is not None
    assert (held.status, held.hold_reason) == ("pending", "quiet_hours")


async def test_the_command_line(session: AsyncSession, capsys: pytest.CaptureFixture[str]) -> None:
    assert await run(["--key", "cli:1", "--url", "/today", "Title", "Body"]) == 0
    assert await run(["--key", "cli:1", "Title", "Body"]) == 0

    out = capsys.readouterr().out
    assert "Notification " in out
    assert "Already sent: cli:1" in out
    row = await session.scalar(select(Notification))
    assert row is not None
    assert (row.title, row.body, row.url) == ("Title", "Body", "/today")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("v1.2.3", "1.2.3"), ("1.0.0", "1.0.0"), (" v2.0.0 ", "2.0.0"), ("", DEV_VERSION)],
)
def test_the_version_comes_from_app_version(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: str
) -> None:
    monkeypatch.setenv("APP_VERSION", value)
    assert _version() == expected


def test_without_app_version_it_is_the_dev_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    assert _version() == DEV_VERSION
