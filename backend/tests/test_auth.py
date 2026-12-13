"""Auth: password login, session cookie, logout, rate limit, CSRF origin check."""

import httpx
import pytest

from app.auth import RateLimiter, _cli, hash_password, verify_password
from conftest import TEST_ORIGIN, TEST_PASSWORD


async def test_api_routes_need_a_session(client: httpx.AsyncClient) -> None:
    for path in ("/api/auth/me", "/api/tasks", "/api/views/today"):
        response = await client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "unauthorized"


async def test_wrong_password_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/auth/login", json={"password": "nope"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "wrong_password"
    assert "set-cookie" not in response.headers


async def test_login_sets_a_strict_http_only_30_day_cookie(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/auth/login", json={"password": TEST_PASSWORD})

    assert response.status_code == 200
    assert response.json() == {"authenticated": True}
    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith("aipm_session=")
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "max-age=2592000" in cookie
    assert "secure" not in cookie  # plain http in tests; Secure is set when APP_ENV=prod
    me = await client.get("/api/auth/me")
    assert me.json() == {"authenticated": True, "timezone": "Australia/Sydney"}


async def test_logout_ends_the_session(auth_client: httpx.AsyncClient) -> None:
    assert (await auth_client.post("/api/auth/logout")).status_code == 204
    assert (await auth_client.get("/api/auth/me")).status_code == 401


async def test_sixth_login_attempt_in_a_minute_is_rate_limited(
    client: httpx.AsyncClient,
) -> None:
    for _ in range(5):
        response = await client.post("/api/auth/login", json={"password": "nope"})
        assert response.status_code == 401

    response = await client.post("/api/auth/login", json={"password": TEST_PASSWORD})

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


def test_rate_limiter_window_slides() -> None:
    now = [0.0]
    limiter = RateLimiter(limit=2, window=60, clock=lambda: now[0])

    assert limiter.hit("ip") and limiter.hit("ip")
    assert not limiter.hit("ip")
    assert limiter.hit("other-ip")
    now[0] = 60.0
    assert limiter.hit("ip")


@pytest.mark.parametrize(
    ("headers", "status", "code"),
    [
        ({}, 403, "bad_origin"),
        ({"Origin": "https://evil.example"}, 403, "bad_origin"),
        ({"Origin": TEST_ORIGIN, "Content-Type": "text/plain"}, 415, "unsupported_media_type"),
    ],
)
async def test_state_changing_requests_need_origin_and_json(
    auth_client: httpx.AsyncClient, headers: dict[str, str], status: int, code: str
) -> None:
    del auth_client.headers["Origin"]
    response = await auth_client.post("/api/tasks", content=b'{"title": "x"}', headers=headers)

    assert response.status_code == status
    assert response.json()["error"]["code"] == code


async def test_reads_do_not_need_an_origin(auth_client: httpx.AsyncClient) -> None:
    del auth_client.headers["Origin"]
    assert (await auth_client.get("/api/tasks")).status_code == 200


def test_password_hashing_round_trip() -> None:
    hashed = hash_password("s3cret")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "s3cret")
    assert not verify_password(hashed, "wrong")
    assert not verify_password("not-a-hash", "s3cret")


def test_hash_password_cli_prints_a_quoted_env_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert _cli(["hash"], ask=lambda _: "s3cret") == 0

    line = capsys.readouterr().out.strip()
    assert line.startswith("APP_PASSWORD_HASH='$argon2id$") and line.endswith("'")
    assert verify_password(line.split("'")[1], "s3cret")


def test_hash_password_cli_rejects_mismatched_passwords() -> None:
    answers = iter(["one", "two"])
    assert _cli(["hash"], ask=lambda _: next(answers)) == 1


def test_mcp_token_cli_prints_a_quoted_env_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert _cli(["mcp-token"]) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith("MCP_TOKEN='") and line.endswith("'")
    assert len(line) > len("MCP_TOKEN=''") + 30
