"""App factory: error handlers, auth, the routers and MCP servers of the enabled features,
and the agent runtime (app.state.agent)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI
from pydantic import BaseModel
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import __version__
from app.auth import install_auth, require_auth
from app.auth import router as auth_router
from app.config import Settings, get_settings
from app.core.agent import AgentRuntime
from app.core.errors import install_error_handlers
from app.core.features import load_features
from app.core.features_api import router as features_router
from app.core.logs import RequestIdMiddleware
from app.core.mcp import mount_mcp_servers, run_lifespans
from app.core.notifications_api import router as notifications_router


class Health(BaseModel):
    status: Literal["ok"]
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    features = load_features(settings.feature_names)

    mcp_apps: list[FastAPI] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with run_lifespans(mcp_apps):
            try:
                yield
            finally:
                agent: AgentRuntime = app.state.agent
                await agent.aclose()

    app = FastAPI(title="AI PM", version=__version__, lifespan=lifespan)
    app.state.features = features
    app.state.agent = AgentRuntime(features, settings)
    install_error_handlers(app)
    install_auth(app, settings)
    # Added last, so they run first: the client address, then the request id and access log.
    app.add_middleware(RequestIdMiddleware)
    if settings.trusted_proxy_list:
        app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=settings.trusted_proxy_list)

    public = APIRouter(prefix="/api")

    @public.get("/health", tags=["system"])
    async def health() -> Health:  # pyright: ignore[reportUnusedFunction]
        """Liveness check for Docker and uptime monitors. No auth, no database."""
        return Health(status="ok", version=__version__)

    public.include_router(auth_router)
    for feature in features:
        if feature.public_router is not None:
            public.include_router(feature.public_router)
    app.include_router(public)

    app.include_router(features_router, prefix="/api", dependencies=[Depends(require_auth)])
    app.include_router(notifications_router, prefix="/api", dependencies=[Depends(require_auth)])
    for feature in features:
        if feature.router is not None:
            app.include_router(feature.router, prefix="/api", dependencies=[Depends(require_auth)])
    mcp_apps.extend(mount_mcp_servers(app, features, settings.mcp_token.get_secret_value()))
    return app


app = create_app()
