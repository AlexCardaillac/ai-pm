"""Request ids, the access log and JSON log lines."""

import json
import logging
import re
import sys
from collections.abc import Iterator

import httpx
import pytest

from app.core.logs import JsonFormatter, configure_logging, request_id


async def test_every_response_carries_a_new_request_id(client: httpx.AsyncClient) -> None:
    first = await client.get("/api/health")
    second = await client.get("/api/health")

    assert re.fullmatch(r"[0-9a-f]{32}", first.headers["x-request-id"])
    assert first.headers["x-request-id"] != second.headers["x-request-id"]


async def test_the_proxys_request_id_is_kept_and_a_malformed_one_replaced(
    client: httpx.AsyncClient,
) -> None:
    kept = await client.get("/api/health", headers={"X-Request-ID": "caddy-1234abcd"})
    replaced = await client.get("/api/health", headers={"X-Request-ID": "no spaces <script>"})

    assert kept.headers["x-request-id"] == "caddy-1234abcd"
    assert re.fullmatch(r"[0-9a-f]{32}", replaced.headers["x-request-id"])


async def test_access_log_has_status_and_duration_but_no_query_string(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.access")

    await client.get("/api/google/callback?code=secret-code&state=s")
    await client.get("/api/auth/me")

    lines = [r for r in caplog.records if r.name == "app.access"]
    assert [r.getMessage() for r in lines][-1] == "GET /api/auth/me 401"
    fields = lines[-1].fields  # pyright: ignore[reportAttributeAccessIssue, reportUnknownVariableType, reportUnknownMemberType]
    assert fields["status"] == 401
    assert fields["duration_ms"] >= 0
    assert all("secret-code" not in r.getMessage() for r in lines)
    assert all("secret-code" not in str(r.fields) for r in lines)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownArgumentType]


async def test_successful_health_checks_are_not_logged(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.access")

    await client.get("/api/health")

    assert not [r for r in caplog.records if r.name == "app.access"]


def test_json_lines_carry_the_request_id_fields_and_exception() -> None:
    record = logging.LogRecord("app.x", logging.ERROR, __file__, 1, "failed %s", ("run",), None)
    record.fields = {"thread": 7}
    try:
        raise ValueError("boom")
    except ValueError:
        record.exc_info = sys.exc_info()
    token = request_id.set("abc123def456")
    try:
        line = JsonFormatter().format(record)
    finally:
        request_id.reset(token)

    entry = json.loads(line)
    assert entry["level"] == "error"
    assert entry["logger"] == "app.x"
    assert entry["message"] == "failed run"
    assert entry["request_id"] == "abc123def456"
    assert entry["thread"] == 7
    assert "ValueError: boom" in entry["exc"]
    assert "\n" not in line


@pytest.fixture
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    access = logging.getLogger("uvicorn.access")
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    access.disabled = False
    for name in ("httpx", "httpcore", "apscheduler"):
        logging.getLogger(name).setLevel(logging.NOTSET)


@pytest.mark.usefixtures("restore_logging")
def test_configure_logging_routes_everything_through_one_json_handler() -> None:
    configure_logging(json_lines=True)

    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonFormatter)
    assert logging.getLogger("uvicorn.access").disabled
    assert logging.getLogger("uvicorn.error").propagate
    assert logging.getLogger("apscheduler").level == logging.WARNING
