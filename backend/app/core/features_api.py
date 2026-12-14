"""`GET /features`: the enabled features (FEATURES in .env), so the app shows only their screens.

Core, because the feature registry is core. The app falls back to every screen while it doesn't
know the answer, so this only hides screens; the server refuses a disabled feature's requests
anyway (its routes aren't mounted).
"""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.core.features import Feature

router = APIRouter(tags=["system"])


class FeaturesOut(BaseModel):
    enabled: list[str] = Field(description="Enabled feature names, in FEATURES order")


@router.get("/features")
async def enabled_features(request: Request) -> FeaturesOut:
    """The features this server runs."""
    features: list[Feature] = request.app.state.features
    return FeaturesOut(enabled=[feature.name for feature in features])
