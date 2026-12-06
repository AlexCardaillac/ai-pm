"""Briefing routes, with scripted models."""

import httpx
from langchain_core.messages import AIMessage

from app.features.briefing.tests.conftest import Models


async def test_the_routes_need_the_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/briefing/today")).status_code == 401
    assert (await client.post("/api/briefing/send")).status_code == 401


async def test_today_send_and_dismiss(auth_client: httpx.AsyncClient, models: Models) -> None:
    first = (await auth_client.get("/api/briefing/today")).json()
    assert first["briefing"] is None

    models.planning.append(AIMessage("Grant report first."))
    sent = await auth_client.post("/api/briefing/send")
    assert sent.status_code == 200, sent.text
    assert sent.json()["text"] == "Grant report first."

    today = (await auth_client.get("/api/briefing/today")).json()
    assert today["briefing"]["source"] == "planning"
    assert today["briefing"]["dismissed"] is False
    assert today["date"] == today["briefing"]["date"]

    assert (await auth_client.post("/api/briefing/today/dismiss")).status_code == 204
    today = (await auth_client.get("/api/briefing/today")).json()
    assert today["briefing"]["dismissed"] is True

    history = (await auth_client.get("/api/notifications")).json()
    assert [n["title"] for n in history] == ["Morning briefing"]


async def test_the_briefing_time_is_saved(auth_client: httpx.AsyncClient) -> None:
    assert (await auth_client.get("/api/briefing/settings")).json() == {"time": "07:30:00"}
    saved = await auth_client.put("/api/briefing/settings", json={"time": "06:45"})
    assert saved.status_code == 200
    assert (await auth_client.get("/api/briefing/settings")).json() == {"time": "06:45:00"}
    late = await auth_client.put("/api/briefing/settings", json={"time": "12:00"})
    assert late.status_code == 422
