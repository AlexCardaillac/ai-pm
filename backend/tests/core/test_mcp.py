"""/mcp/<feature>/ is served over streamable HTTP and needs the bearer token."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI

from app.config import get_settings

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@asynccontextmanager
async def mcp_http(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Runs the app's lifespan (the MCP session managers) in the test's own task: anyio
    cancel scopes can't be entered in a fixture and left in the test."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as http:
            yield http


@pytest.mark.parametrize("authorization", [None, "Bearer wrong", "Basic abc"])
async def test_mcp_rejects_requests_without_the_token(
    app: FastAPI, authorization: str | None
) -> None:
    headers = dict(HEADERS)
    if authorization:
        headers["Authorization"] = authorization
    async with mcp_http(app) as http:
        response = await http.post("/mcp/tasks/", json=INITIALIZE, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_mcp_answers_with_the_token(app: FastAPI) -> None:
    token = get_settings().mcp_token.get_secret_value()
    async with mcp_http(app) as http:
        response = await http.post(
            "/mcp/tasks/", json=INITIALIZE, headers={**HEADERS, "Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200, response.text
    assert '"serverInfo"' in response.text
    assert '"tasks"' in response.text


async def test_the_agent_reaches_the_tools_over_http_with_the_token(app: FastAPI) -> None:
    """The production path: MCPAdapter -> streamable HTTP -> /mcp/tasks/ with the bearer
    token (served in-process here through an ASGI transport instead of a socket)."""
    from typing import Any

    import httpx2
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    from app.core.agent import AgentSetupError, discover_tools
    from app.core.mcp import http_targets

    def factory(
        headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout | None = None,
        auth: httpx2.Auth | None = None,
        **options: Any,  # FastMCP also passes e.g. follow_redirects
    ) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            headers=headers,
            timeout=timeout,
            auth=auth,
            **options,
        )

    settings = get_settings()
    # The app builds one authenticated HTTP client per feature with an MCP server.
    targets = http_targets(app.state.features, base_url=settings.mcp_base_url, token="t")
    assert list(targets) == ["tasks", "google"]
    async with mcp_http(app):
        good = Client(
            StreamableHttpTransport(
                f"{settings.mcp_base_url}/tasks/",
                auth=settings.mcp_token.get_secret_value(),
                httpx_client_factory=factory,
            )
        )
        tools = await discover_tools(app.state.features, {"tasks": good})
        listed = next(t for t in tools if t.name == "list_tasks")
        assert await listed.ainvoke({}) == []

        bad = Client(
            StreamableHttpTransport(
                f"{settings.mcp_base_url}/tasks/", auth="wrong", httpx_client_factory=factory
            )
        )
        with pytest.raises(AgentSetupError, match=r"Can.t reach the tasks MCP server"):
            await discover_tools(app.state.features, {"tasks": bad})
