"""App factory. From Milestone 1 it also loads the enabled features and mounts their routers."""

from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from app import __version__


class Health(BaseModel):
    status: Literal["ok"]
    version: str


def create_app() -> FastAPI:
    app = FastAPI(title="AI PM", version=__version__)
    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["system"])
    async def health() -> Health:  # pyright: ignore[reportUnusedFunction]
        """Liveness check for Docker and uptime monitors. No auth, no database."""
        return Health(status="ok", version=__version__)

    app.include_router(api)
    return app


app = create_app()
