"""The Google connection and the calendar, for the REST routes and the agent's tools.

Network calls never run inside a database transaction, so the functions that call Google
use one short transaction per database step instead of one for the whole call.
"""

from contextlib import suppress
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.app_settings import load_setting, save_setting
from app.core.clock import now_utc, owner_tz
from app.core.errors import AppError, Invalid
from app.core.events import emit
from app.core.notifications import load_prefs
from app.features.google import oauth
from app.features.google.client import (
    CalendarApi,
    CalendarEvent,
    HttpCalendar,
    NewEvent,
    calendar_override,
)
from app.features.google.models import GoogleCredential, OAuthState
from app.features.google.oauth import (
    CALENDAR_SCOPE,
    NOT_CONNECTED,
    GoogleNotConnected,
    ReconnectNeeded,
    TokenSet,
)
from app.features.google.schemas import GoogleStatus, WorkingHours
from app.features.google.slots import Slot, find_free_slots

STATE_TTL = timedelta(minutes=10)
SETTINGS_KEY = "google"
EVENT_CREATED = "calendar.event_created"
MAX_EVENT_LENGTH = timedelta(hours=24)
MISSING_SCOPE = (
    "Calendar access wasn't granted. Connect Google again and tick the calendar permission."
)


# --- the connection --------------------------------------------------------------------------


async def get_status(session: AsyncSession) -> GoogleStatus:
    if not oauth.configured():
        return GoogleStatus(status="not_configured")
    async with session.begin():
        row = await session.get(GoogleCredential, 1)
        if row is None:
            return GoogleStatus(status="not_connected")
        return GoogleStatus(
            status="connected" if row.status == "connected" else "needs_reconnect",
            scopes=row.scopes.split(),
            connected_at=row.connected_at,
            error=row.error,
        )


async def start_connect(
    session: AsyncSession, *, redirect_uri: str, now: datetime | None = None
) -> str:
    """Remember a new state and PKCE verifier; return Google's consent page URL."""
    now = now or now_utc()
    verifier, challenge = oauth.new_pkce()
    state = oauth.secrets.token_urlsafe(32)
    url = oauth.authorization_url(redirect_uri=redirect_uri, state=state, challenge=challenge)
    async with session.begin():
        await session.execute(delete(OAuthState).where(OAuthState.created_at < now - STATE_TTL))
        session.add(
            OAuthState(
                state=state, code_verifier=verifier, redirect_uri=redirect_uri, created_at=now
            )
        )
    return url


async def _store(session: AsyncSession, tokens: TokenSet, *, now: datetime) -> None:
    ok = tokens.has_scope(CALENDAR_SCOPE)
    values = {
        "token_encrypted": oauth.encrypt(tokens),
        "scopes": tokens.scopes,
        "status": "connected" if ok else "needs_reconnect",
        "error": None if ok else MISSING_SCOPE,
        "connected_at": now,
        "updated_at": now,
    }
    async with session.begin():
        await session.execute(
            insert(GoogleCredential)
            .values(id=1, **values)
            .on_conflict_do_update(index_elements=[GoogleCredential.id], set_=values)
        )


async def finish_connect(
    session: AsyncSession, *, state: str, code: str, now: datetime | None = None
) -> None:
    """Google's callback: check the state (once, within STATE_TTL), swap the code for tokens
    and store them encrypted."""
    now = now or now_utc()
    async with session.begin():
        pending = await session.scalar(
            delete(OAuthState).where(OAuthState.state == state).returning(OAuthState)
        )
    if pending is None or now - pending.created_at > STATE_TTL:
        raise Invalid(
            "This connect attempt expired or was already used. Tap Connect Google again.",
            code="google_state",
        )
    tokens = await oauth.exchange_code(
        code=code, verifier=pending.code_verifier, redirect_uri=pending.redirect_uri, now=now
    )
    await _store(session, tokens, now=now)
    if not tokens.has_scope(CALENDAR_SCOPE):
        raise Invalid(MISSING_SCOPE, code="google_scope")


async def disconnect(session: AsyncSession) -> None:
    """Forget the stored token here, then ask Google to revoke it (best effort)."""
    async with session.begin():
        row = await session.get(GoogleCredential, 1)
        if row is None:
            return
        stored = row.token_encrypted
        await session.delete(row)
    with suppress(AppError):  # unreadable or unconfigured: nothing to revoke with
        await oauth.revoke(oauth.decrypt(stored))


async def _mark_reconnect(session: AsyncSession, error: str, *, now: datetime) -> None:
    async with session.begin():
        row = await session.get(GoogleCredential, 1)
        if row is not None:
            row.status = "needs_reconnect"
            row.error = error
            row.updated_at = now


async def access_token(session: AsyncSession, *, now: datetime | None = None) -> str:
    """A valid access token, refreshed when it is about to expire. A refused refresh marks
    the connection "needs reconnect"."""
    now = now or now_utc()
    async with session.begin():
        row = await session.get(GoogleCredential, 1)
        if row is None:
            raise GoogleNotConnected(NOT_CONNECTED)
        if row.status != "connected":
            raise ReconnectNeeded(row.error or "Connect Google again in Settings.")
        stored = row.token_encrypted
    try:
        tokens = oauth.decrypt(stored)
        if not tokens.expired(now):
            return tokens.access_token
        tokens = await oauth.refresh(tokens, now=now)
    except ReconnectNeeded as exc:
        await _mark_reconnect(session, exc.message, now=now)
        raise
    async with session.begin():
        row = await session.get(GoogleCredential, 1)
        if row is not None:
            row.token_encrypted = oauth.encrypt(tokens)
            row.scopes = tokens.scopes
            row.updated_at = now
    return tokens.access_token


async def get_calendar(session: AsyncSession, *, now: datetime | None = None) -> CalendarApi:
    override = calendar_override()
    if override is not None:
        return override
    return HttpCalendar(await access_token(session, now=now), owner_tz())


# --- working hours ---------------------------------------------------------------------------


async def read_hours(session: AsyncSession) -> WorkingHours:
    async with session.begin():
        return await load_setting(session, SETTINGS_KEY, WorkingHours)


async def save_hours(session: AsyncSession, hours: WorkingHours) -> WorkingHours:
    async with session.begin():
        await save_setting(session, SETTINGS_KEY, hours)
    return hours


# --- the calendar ----------------------------------------------------------------------------


async def list_events(
    session: AsyncSession, *, start: datetime, end: datetime, now: datetime | None = None
) -> list[CalendarEvent]:
    now = now or now_utc()
    calendar = await get_calendar(session, now=now)
    try:
        return await calendar.list_events(start, end)
    except ReconnectNeeded as exc:
        await _mark_reconnect(session, exc.message, now=now)
        raise


async def free_slots(
    session: AsyncSession,
    *,
    duration: timedelta,
    window_start: datetime,
    window_end: datetime,
    limit: int = 5,
    now: datetime | None = None,
) -> list[Slot]:
    """Free slots in working hours, outside quiet hours, never in the past."""
    now = now or now_utc()
    start = max(window_start, now)
    if window_end <= start:
        return []
    async with session.begin():
        hours = await load_setting(session, SETTINGS_KEY, WorkingHours)
        prefs = await load_prefs(session)
    events = await list_events(session, start=start, end=window_end, now=now)
    return find_free_slots(
        events,
        window_start=start,
        window_end=window_end,
        duration=duration,
        hours=hours,
        tz=owner_tz(),
        quiet=(prefs.quiet_start, prefs.quiet_end),
        limit=limit,
    )


async def create_event(
    session: AsyncSession, new: NewEvent, *, now: datetime | None = None
) -> CalendarEvent:
    now = now or now_utc()
    summary = new.summary.strip()
    if not summary:
        raise Invalid("The event needs a title", code="event_summary")
    if new.start.tzinfo is None or new.end.tzinfo is None:
        raise Invalid("Event times need a timezone", code="event_time")
    if new.end <= new.start:
        raise Invalid("The event must end after it starts", code="event_time")
    if new.end - new.start > MAX_EVENT_LENGTH:
        raise Invalid("Events can last 24 hours at most", code="event_time")
    calendar = await get_calendar(session, now=now)
    try:
        event = await calendar.create_event(
            NewEvent(summary=summary, start=new.start, end=new.end, description=new.description)
        )
    except ReconnectNeeded as exc:
        await _mark_reconnect(session, exc.message, now=now)
        raise
    async with session.begin():
        await emit(
            session,
            EVENT_CREATED,
            entity_type="calendar_event",
            entity_id=event.id,
            payload={
                "summary": event.summary,
                "start": event.start.isoformat(),
                "end": event.end.isoformat(),
            },
        )
    return event
