"""REST routes: today's briefing, dismiss, send now and the briefing time."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import owner_today
from app.db import get_session
from app.features.briefing import service
from app.features.briefing.schemas import BriefingOut, BriefingSettings, BriefingToday

router = APIRouter(prefix="/briefing", tags=["briefing"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/today")
async def today(session: SessionDep) -> BriefingToday:
    """Today's briefing (owner's date), or null before it is written."""
    return await service.get_today(session, today=owner_today())


@router.post("/today/dismiss", status_code=204)
async def dismiss(session: SessionDep) -> Response:
    """Hide today's card on the Today screen."""
    await service.dismiss(session, today=owner_today())
    return Response(status_code=204)


@router.post("/send")
async def send(session: SessionDep) -> BriefingOut:
    """Write today's briefing if needed and push it now, whatever the time."""
    return await service.send_now(session)


@router.get("/settings")
async def read_settings(session: SessionDep) -> BriefingSettings:
    return await service.read_settings(session)


@router.put("/settings")
async def write_settings(body: BriefingSettings, session: SessionDep) -> BriefingSettings:
    return await service.save_settings(session, body)
