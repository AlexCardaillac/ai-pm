"""REST routes: status, connect, the OAuth callback, disconnect and working hours."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db import get_session
from app.features.google import service
from app.features.google.schemas import ConnectOut, GoogleStatus, WorkingHours

log = logging.getLogger(__name__)

CALLBACK_PATH = "/api/google/callback"
SETTINGS_PAGE = "/settings"

router = APIRouter(prefix="/google", tags=["google"])
# No session cookie on this one: Google's redirect is a cross-site navigation, and the
# SameSite=Strict cookie isn't sent with it. The single-use state stands in for it.
public_router = APIRouter(prefix="/google", tags=["google"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/status")
async def status(session: SessionDep) -> GoogleStatus:
    return await service.get_status(session)


@router.post("/connect")
async def connect(request: Request, session: SessionDep) -> ConnectOut:
    """Start connecting: open the returned URL. Google sends the browser back to
    <this page's origin>/api/google/callback, which must be registered in Google Cloud."""
    origin = request.headers.get("origin") or str(request.base_url)
    redirect_uri = origin.rstrip("/") + CALLBACK_PATH
    url = await service.start_connect(session, redirect_uri=redirect_uri)
    return ConnectOut(authorization_url=url)


@public_router.get("/callback", include_in_schema=False)
async def callback(
    session: SessionDep,
    state: str = "",
    code: str = "",
    error: str = "",
) -> RedirectResponse:
    """Where Google returns the browser. Always ends on Settings with ?google=<outcome>."""
    outcome = "connected"
    if error or not state or not code:
        outcome = "denied" if error == "access_denied" else "error"
        log.warning("Google connect did not finish: %s", error or "missing state or code")
    else:
        try:
            await service.finish_connect(session, state=state, code=code)
        except AppError as exc:
            outcome = "error"
            log.warning("Google connect failed: %s (%s)", exc.message, exc.code)
    return RedirectResponse(f"{SETTINGS_PAGE}?google={outcome}", status_code=303)


@router.post("/disconnect", status_code=204)
async def disconnect(session: SessionDep) -> Response:
    """Forget the stored token and ask Google to revoke it."""
    await service.disconnect(session)
    return Response(status_code=204)


@router.get("/settings")
async def read_settings(session: SessionDep) -> WorkingHours:
    """Working hours for free slots."""
    return await service.read_hours(session)


@router.put("/settings")
async def write_settings(body: WorkingHours, session: SessionDep) -> WorkingHours:
    return await service.save_hours(session, body)
