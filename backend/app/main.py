"""App factory: error handlers, auth, then the routers of the enabled features."""

from typing import Literal

from fastapi import APIRouter, Depends, FastAPI
from pydantic import BaseModel

from app import __version__
from app.auth import install_auth, require_auth
from app.auth import router as auth_router
from app.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.features import load_features


class Health(BaseModel):
    status: Literal["ok"]
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    features = load_features(settings.feature_names)

    app = FastAPI(title="AI PM", version=__version__)
    app.state.features = features
    install_error_handlers(app)
    install_auth(app, settings)

    public = APIRouter(prefix="/api")

    @public.get("/health", tags=["system"])
    async def health() -> Health:  # pyright: ignore[reportUnusedFunction]
        """Liveness check for Docker and uptime monitors. No auth, no database."""
        return Health(status="ok", version=__version__)

    public.include_router(auth_router)
    app.include_router(public)

    for feature in features:
        if feature.router is not None:
            app.include_router(feature.router, prefix="/api", dependencies=[Depends(require_auth)])
    return app


app = create_app()
