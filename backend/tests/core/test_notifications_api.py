from datetime import UTC, datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.notifications import Candidate, NotificationPrefs, submit


async def test_settings_defaults_list_every_rule(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/api/settings")
    assert response.status_code == 200
    body = response.json()
    assert body["timezone"] == "Australia/Sydney"
    assert body["quiet_hours"] == {"start": "21:30:00", "end": "07:30:00"}
    assert {rule["name"]: rule["enabled"] for rule in body["rules"]} == {
        "tasks.due_tomorrow": True,
        "tasks.reminder": True,
        "tasks.unblocked": True,
        "agent.approval": True,
        "briefing.morning": True,
    }


async def test_patch_changes_only_what_is_sent(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.patch("/api/settings", json={"rules": {"tasks.reminder": False}})
    assert response.status_code == 200, response.text
    response = await auth_client.patch(
        "/api/settings", json={"quiet_hours": {"start": "22:00", "end": "06:45"}}
    )
    body = response.json()
    assert body["quiet_hours"] == {"start": "22:00:00", "end": "06:45:00"}
    enabled = {rule["name"]: rule["enabled"] for rule in body["rules"]}
    assert enabled["tasks.reminder"] is False
    assert enabled["tasks.unblocked"] is True

    response = await auth_client.patch("/api/settings", json={"rules": {"tasks.reminder": True}})
    assert all(rule["enabled"] for rule in response.json()["rules"])


async def test_unknown_rules_are_refused(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.patch("/api/settings", json={"rules": {"nope": False}})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_rule"


async def test_recent_notifications_newest_first(
    auth_client: httpx.AsyncClient, session: AsyncSession
) -> None:
    now = datetime(2026, 12, 8, 1, tzinfo=UTC)
    async with session.begin():
        for key in ("one", "two"):
            await submit(
                session,
                "test.rule",
                Candidate(key, f"Title {key}", "body", "/today"),
                now=now,
                prefs=NotificationPrefs(),
            )
    response = await auth_client.get("/api/notifications", params={"limit": 1})
    assert response.status_code == 200
    [item] = response.json()
    assert item["title"] == "Title two"
    assert item["status"] == "queued"
    assert item["hold_reason"] is None


async def test_settings_need_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/settings")).status_code == 401
    assert (await client.get("/api/notifications")).status_code == 401
