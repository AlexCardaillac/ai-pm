import httpx
import pytest
from fastapi import FastAPI

from app.config import get_settings
from app.features.push.sender import get_sender
from app.features.push.tests.conftest import FakeSender, endpoint, subscription_json


@pytest.fixture
def with_vapid(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "vapid_public_key", "BPublicKey")
    monkeypatch.setattr(settings, "vapid_private_key", "private")
    monkeypatch.setattr(settings, "vapid_subject", "mailto:owner@example.test")


async def test_vapid_key_is_503_until_configured(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/api/push/vapid-public-key")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "push_not_configured"


@pytest.mark.usefixtures("with_vapid")
async def test_vapid_key(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/api/push/vapid-public-key")
    assert response.status_code == 200
    assert response.json() == {"public_key": "BPublicKey"}


async def test_subscribe_list_unsubscribe(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/api/push/subscriptions", json=subscription_json(1), headers={"User-Agent": "Pixel"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["user_agent"] == "Pixel"
    listed = await auth_client.get("/api/push/subscriptions")
    assert [item["user_agent"] for item in listed.json()] == ["Pixel"]

    response = await auth_client.request(
        "DELETE", "/api/push/subscriptions", json={"endpoint": endpoint(1)}
    )
    assert response.status_code == 204
    assert (await auth_client.get("/api/push/subscriptions")).json() == []


async def test_subscription_endpoint_must_be_https(auth_client: httpx.AsyncClient) -> None:
    bad = subscription_json(1) | {"endpoint": "http://push.example.test/x"}
    response = await auth_client.post("/api/push/subscriptions", json=bad)
    assert response.status_code == 422


async def test_test_push(app: FastAPI, auth_client: httpx.AsyncClient) -> None:
    fake = FakeSender()
    app.dependency_overrides[get_sender] = lambda: fake
    try:
        response = await auth_client.post("/api/push/test")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "no_push_subscription"

        await auth_client.post("/api/push/subscriptions", json=subscription_json(1))
        response = await auth_client.post("/api/push/test")
        assert response.status_code == 200, response.text
        assert response.json() == {"sent": 1, "failed": 0, "removed": 0}
        [(sent_to, message)] = fake.sent
        assert sent_to == endpoint(1)
        assert message.url == "/settings"
    finally:
        app.dependency_overrides.clear()


async def test_push_routes_need_login(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/push/test")).status_code == 401
