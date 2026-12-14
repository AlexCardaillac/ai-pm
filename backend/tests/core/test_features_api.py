"""`GET /api/features`: what the app uses to show only the enabled features' screens."""

from collections.abc import AsyncIterator

import httpx
import pytest

from app.config import get_settings
from app.main import create_app
from conftest import TEST_ORIGIN, TEST_PASSWORD, truncate_all


async def test_lists_the_enabled_features_in_order(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/api/features")
    assert response.status_code == 200
    assert response.json() == {"enabled": get_settings().feature_names}
    assert (await auth_client.get("/api/google/status")).status_code == 200


async def test_needs_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/features")).status_code == 401


@pytest.fixture
async def without_google_and_briefing(database: str) -> AsyncIterator[httpx.AsyncClient]:
    settings = get_settings().model_copy(update={"features": "tasks,chat,push"})
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url=TEST_ORIGIN, headers={"Origin": TEST_ORIGIN}
    ) as http:
        login = await http.post("/api/auth/login", json={"password": TEST_PASSWORD})
        assert login.status_code == 200, login.text
        yield http
    await app.state.agent.aclose()
    await truncate_all()


async def test_a_feature_left_out_of_features_is_not_listed_or_served(
    without_google_and_briefing: httpx.AsyncClient,
) -> None:
    http = without_google_and_briefing
    assert (await http.get("/api/features")).json() == {"enabled": ["tasks", "chat", "push"]}
    assert (await http.get("/api/google/status")).status_code == 404
