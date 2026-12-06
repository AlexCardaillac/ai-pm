"""The web OAuth flow and the Google routes, against a fake Google (conftest.FakeGoogle)."""

import base64
import hashlib
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.features.google import oauth
from app.features.google.models import GoogleCredential, OAuthState
from app.features.google.tests.conftest import REFRESH, FakeGoogle

CALLBACK = "http://testserver/api/google/callback"


async def start(client: httpx.AsyncClient) -> dict[str, str]:
    response = await client.post("/api/google/connect")
    assert response.status_code == 200, response.text
    url = response.json()["authorization_url"]
    assert url.startswith(oauth.AUTH_URL + "?")
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def come_back(client: httpx.AsyncClient, **params: str) -> str:
    """Google's redirect to the callback, without the session cookie (SameSite=Strict)."""
    cookies = dict(client.cookies)
    client.cookies.clear()
    try:
        response = await client.get("/api/google/callback", params=params)
    finally:
        client.cookies.update(cookies)
    assert response.status_code == 303, response.text
    return response.headers["location"]


async def connect(client: httpx.AsyncClient) -> None:
    query = await start(client)
    assert await come_back(client, state=query["state"], code="4/fake-code") == (
        "/settings?google=connected"
    )


async def test_the_routes_need_the_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/google/status")).status_code == 401
    assert (await client.post("/api/google/connect")).status_code == 401


async def test_status_before_connecting(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/api/google/status")
    assert response.json() == {
        "status": "not_connected",
        "scopes": [],
        "connected_at": None,
        "error": None,
    }


async def test_connect_asks_for_the_calendar_only_with_pkce(
    auth_client: httpx.AsyncClient,
) -> None:
    query = await start(auth_client)
    assert query["client_id"] == get_settings().google_client_id
    assert query["redirect_uri"] == CALLBACK  # from the page's Origin
    assert query["scope"] == "https://www.googleapis.com/auth/calendar.events"
    assert (query["access_type"], query["prompt"]) == ("offline", "consent")
    assert query["code_challenge_method"] == "S256"
    assert len(query["state"]) >= 32


async def test_the_full_flow_stores_an_encrypted_token(
    auth_client: httpx.AsyncClient, fake_google: FakeGoogle, session: AsyncSession
) -> None:
    query = await start(auth_client)
    location = await come_back(auth_client, state=query["state"], code="4/fake-code")
    assert location == "/settings?google=connected"

    [exchange] = fake_google.calls(oauth.TOKEN_URL)
    form = fake_google.form(exchange)
    assert form["code"] == "4/fake-code"
    assert form["redirect_uri"] == CALLBACK
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == query["code_challenge"]

    status = (await auth_client.get("/api/google/status")).json()
    assert status["status"] == "connected"
    assert status["scopes"] == [oauth.CALENDAR_SCOPE]
    async with session.begin():
        row = await session.get(GoogleCredential, 1)
        assert row is not None
        assert REFRESH not in row.token_encrypted
        assert oauth.decrypt(row.token_encrypted).refresh_token == REFRESH
        # The state was used up.
        assert (await session.scalars(select(OAuthState))).all() == []


async def test_a_state_works_once(auth_client: httpx.AsyncClient, fake_google: FakeGoogle) -> None:
    query = await start(auth_client)
    assert (await come_back(auth_client, state=query["state"], code="c")).endswith("connected")
    assert (await come_back(auth_client, state=query["state"], code="c")).endswith("=error")
    assert (await come_back(auth_client, state="made-up", code="c")).endswith("=error")
    assert len(fake_google.calls(oauth.TOKEN_URL)) == 1


async def test_a_state_expires_after_ten_minutes(
    auth_client: httpx.AsyncClient, fake_google: FakeGoogle, session: AsyncSession
) -> None:
    query = await start(auth_client)
    async with session.begin():
        await session.execute(
            update(OAuthState).values(created_at=OAuthState.created_at - timedelta(minutes=11))
        )
    assert (await come_back(auth_client, state=query["state"], code="c")).endswith("=error")
    assert fake_google.calls(oauth.TOKEN_URL) == []


async def test_declining_on_googles_page(auth_client: httpx.AsyncClient) -> None:
    query = await start(auth_client)
    location = await come_back(auth_client, state=query["state"], error="access_denied")
    assert location == "/settings?google=denied"
    assert (await auth_client.get("/api/google/status")).json()["status"] == "not_connected"


async def test_unticking_the_calendar_permission_needs_a_reconnect(
    auth_client: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    fake_google.scope = "openid"
    query = await start(auth_client)
    assert (await come_back(auth_client, state=query["state"], code="c")).endswith("=error")
    status = (await auth_client.get("/api/google/status")).json()
    assert status["status"] == "needs_reconnect"
    assert "calendar permission" in status["error"]


async def test_disconnect_forgets_and_revokes(
    auth_client: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await connect(auth_client)
    assert (await auth_client.post("/api/google/disconnect")).status_code == 204
    [revoke] = fake_google.calls(oauth.REVOKE_URL)
    assert fake_google.form(revoke) == {"token": REFRESH}
    assert (await auth_client.get("/api/google/status")).json()["status"] == "not_connected"
    # Disconnecting twice is fine.
    assert (await auth_client.post("/api/google/disconnect")).status_code == 204


async def test_without_client_settings_google_is_not_configured(
    auth_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "google_client_secret", None)
    assert (await auth_client.get("/api/google/status")).json()["status"] == "not_configured"
    response = await auth_client.post("/api/google/connect")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "google_not_configured"


async def test_working_hours_default_then_save(auth_client: httpx.AsyncClient) -> None:
    assert (await auth_client.get("/api/google/settings")).json() == {
        "work_start": "09:00:00",
        "work_end": "17:30:00",
        "work_days": [0, 1, 2, 3, 4],
    }
    saved = {"work_start": "08:30:00", "work_end": "16:00:00", "work_days": [3, 1]}
    response = await auth_client.put("/api/google/settings", json=saved)
    assert response.status_code == 200
    assert response.json()["work_days"] == [1, 3]
    assert (await auth_client.get("/api/google/settings")).json()["work_start"] == "08:30:00"

    bad = {"work_start": "17:00", "work_end": "09:00", "work_days": [0]}
    response = await auth_client.put("/api/google/settings", json=bad)
    assert response.status_code == 422
