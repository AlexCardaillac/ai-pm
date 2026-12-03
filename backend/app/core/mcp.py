"""MCP servers of the enabled features, mounted at /mcp/<feature>/ behind a bearer token.

The agent reaches them over streamable HTTP like any other MCP client (Claude Desktop or
Code could use the same URLs later). /mcp is outside /api: no session cookie or CSRF check,
only `Authorization: Bearer <MCP_TOKEN>`. In production Caddy also blocks /mcp from outside
unless EXPOSE_MCP=true (M6).
"""

import secrets
from collections.abc import AsyncGenerator, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastmcp import Client, FastMCP
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import error_response
from app.core.features import Feature

MCP_PREFIX = "/mcp"

# Where the agent's MCP client connects for one feature: an HTTP client in the app, or the
# FastMCP server itself (in-memory transport) in tests and evals.
type McpTarget = Client[Any] | FastMCP[Any]


class BearerAuth:
    """Reject requests without the right bearer token (constant-time comparison)."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            given = dict(scope["headers"]).get(b"authorization", b"")
            if not secrets.compare_digest(given, self.expected):
                response = error_response(401, "unauthorized", "MCP needs a valid bearer token")
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def mcp_features(features: Sequence[Feature]) -> list[Feature]:
    return [feature for feature in features if feature.mcp is not None]


def mount_mcp_servers(app: FastAPI, features: Sequence[Feature], token: str) -> list[FastAPI]:
    """Mount each feature's MCP server; return the sub-apps whose lifespans must run."""
    sub_apps: list[FastAPI] = []
    for feature in mcp_features(features):
        assert feature.mcp is not None
        http_app = feature.mcp.http_app(path="/", stateless_http=True)
        app.mount(f"{MCP_PREFIX}/{feature.name}", BearerAuth(http_app, token))
        sub_apps.append(http_app)  # pyright: ignore[reportArgumentType]
    return sub_apps


@asynccontextmanager
async def run_lifespans(sub_apps: Sequence[FastAPI]) -> AsyncGenerator[None]:
    """Mounted apps' lifespans don't run on their own; the main app's lifespan enters them."""
    async with AsyncExitStack() as stack:
        for sub_app in sub_apps:
            await stack.enter_async_context(sub_app.router.lifespan_context(sub_app))
        yield


def http_targets(features: Sequence[Feature], *, base_url: str, token: str) -> dict[str, McpTarget]:
    """An authenticated HTTP client per feature with an MCP server."""
    base = base_url.rstrip("/")
    targets: dict[str, McpTarget] = {}
    for feature in mcp_features(features):
        client: Client[Any] = Client(f"{base}/{feature.name}/", auth=token)
        targets[feature.name] = client
    return targets


def in_process_targets(features: Sequence[Feature]) -> dict[str, McpTarget]:
    """The servers themselves, reached in memory (tests and evals: no HTTP, no token)."""
    targets: dict[str, McpTarget] = {}
    for feature in mcp_features(features):
        assert feature.mcp is not None
        targets[feature.name] = feature.mcp
    return targets
