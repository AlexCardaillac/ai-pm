"""Behind Caddy the login rate limit keys on the forwarded client address, and only a
trusted proxy can set it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.config import get_settings
from app.main import create_app
from conftest import TEST_ORIGIN

CADDY = "172.18.0.5"
PHONE = "100.64.0.7"
LAPTOP = "100.64.0.8"


@asynccontextmanager
async def app_behind(trusted_proxies: str) -> AsyncIterator[FastAPI]:
    settings = get_settings().model_copy(update={"trusted_proxies": trusted_proxies})
    app = create_app(settings)
    try:
        yield app
    finally:
        await app.state.agent.aclose()


@asynccontextmanager
async def client_from(app: FastAPI, peer: str) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, client=(peer, 40000))
    async with httpx.AsyncClient(
        transport=transport, base_url=TEST_ORIGIN, headers={"Origin": TEST_ORIGIN}
    ) as http:
        yield http


async def wrong_login(http: httpx.AsyncClient, forwarded_for: str) -> int:
    response = await http.post(
        "/api/auth/login", json={"password": "nope"}, headers={"X-Forwarded-For": forwarded_for}
    )
    return response.status_code


async def test_rate_limit_follows_the_forwarded_client_behind_a_trusted_proxy() -> None:
    async with app_behind("172.16.0.0/12") as app, client_from(app, CADDY) as caddy:
        assert [await wrong_login(caddy, PHONE) for _ in range(5)] == [401] * 5
        assert await wrong_login(caddy, PHONE) == 429
        # Another device behind the same proxy has its own budget.
        assert await wrong_login(caddy, LAPTOP) == 401


async def test_a_spoofed_leftmost_address_does_not_reset_the_limit() -> None:
    async with app_behind("172.16.0.0/12") as app, client_from(app, CADDY) as caddy:
        for n in range(5):
            assert await wrong_login(caddy, f"203.0.113.{n}, {PHONE}") == 401
        assert await wrong_login(caddy, f"203.0.113.99, {PHONE}") == 429


async def test_an_untrusted_peer_cannot_choose_its_address() -> None:
    async with app_behind("172.16.0.0/12") as app, client_from(app, PHONE) as phone:
        statuses = [await wrong_login(phone, f"203.0.113.{n}") for n in range(6)]

    assert statuses == [401] * 5 + [429]


async def test_without_trusted_proxies_forwarded_headers_are_ignored() -> None:
    async with app_behind("") as app, client_from(app, CADDY) as caddy:
        statuses = [await wrong_login(caddy, f"100.64.0.{n}") for n in range(6)]

    assert statuses == [401] * 5 + [429]
