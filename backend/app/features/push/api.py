from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.features.push import service
from app.features.push.schemas import (
    PushResult,
    SubscriptionIn,
    SubscriptionOut,
    SubscriptionRemove,
    VapidKeyOut,
)
from app.features.push.sender import PushSender, get_sender, vapid_public_key

router = APIRouter(prefix="/push", tags=["push"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SenderDep = Annotated[PushSender, Depends(get_sender)]


@router.get("/vapid-public-key")
async def public_key() -> VapidKeyOut:
    """The server's VAPID public key. 503 `push_not_configured` until .env has the keys."""
    return VapidKeyOut(public_key=vapid_public_key())


@router.get("/subscriptions")
async def list_subscriptions(session: SessionDep) -> list[SubscriptionOut]:
    return await service.list_subscriptions(session)


@router.post("/subscriptions", status_code=201)
async def subscribe(
    body: SubscriptionIn,
    session: SessionDep,
    user_agent: Annotated[str, Header()] = "",
) -> SubscriptionOut:
    """Register this browser for pushes. Sending the same endpoint again refreshes it."""
    return await service.subscribe(session, body, user_agent=user_agent)


@router.delete("/subscriptions", status_code=204)
async def unsubscribe(body: SubscriptionRemove, session: SessionDep) -> Response:
    await service.unsubscribe(session, body.endpoint)
    return Response(status_code=204)


@router.post("/test")
async def send_test(session: SessionDep, sender: SenderDep) -> PushResult:
    """Send a test push to every subscribed device now (no quiet hours, no daily limit)."""
    return await service.send_test(session, sender)
