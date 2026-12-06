"""Google's web OAuth flow with PKCE, token refresh and revocation, over plain httpx, plus
the Fernet encryption of the stored tokens.

Tests replace the network with `use_transport(httpx.MockTransport(...))`; in APP_ENV=test,
any request without that override is refused, so no test can reach Google.
"""

import base64
import hashlib
import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings
from app.core.errors import AppError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
TIMEOUT_SECONDS = 15.0


class GoogleNotConfigured(AppError):
    status_code = 503
    code = "google_not_configured"


class GoogleNotConnected(AppError):
    status_code = 409
    code = "google_not_connected"


class GoogleError(AppError):
    """Google refused or couldn't be reached."""

    status_code = 502
    code = "google_error"


class ReconnectNeeded(AppError):
    """The stored grant no longer works (revoked, expired, or the key changed)."""

    status_code = 409
    code = "google_reconnect"


NOT_CONNECTED = "Google isn't connected: open Settings and tap Connect Google."


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str
    expires_at: datetime  # timezone-aware
    scopes: str  # space-separated

    def expired(self, now: datetime, *, leeway: timedelta = timedelta(seconds=60)) -> bool:
        return now + leeway >= self.expires_at

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes.split()


# --- configuration and encryption ------------------------------------------------------------


def configured() -> bool:
    try:
        _require_config()
    except GoogleNotConfigured:
        return False
    return True


def _require_config() -> tuple[str, str, str]:
    settings = get_settings()
    if not (
        settings.google_client_id
        and settings.google_client_secret
        and settings.token_encryption_key
    ):
        raise GoogleNotConfigured(
            "Google isn't set up: add GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and "
            "TOKEN_ENCRYPTION_KEY to .env (just gen-token-key)."
        )
    return (
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        settings.token_encryption_key.get_secret_value(),
    )


def _fernet() -> Fernet:
    try:
        return Fernet(_require_config()[2].encode("ascii"))
    except ValueError as exc:
        raise GoogleNotConfigured(
            "TOKEN_ENCRYPTION_KEY isn't a valid key: make a new one with just gen-token-key."
        ) from exc


def encrypt(tokens: TokenSet) -> str:
    data = {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "expires_at": tokens.expires_at.isoformat(),
        "scopes": tokens.scopes,
    }
    return _fernet().encrypt(json.dumps(data).encode("utf-8")).decode("ascii")


def decrypt(token_encrypted: str) -> TokenSet:
    try:
        raw = _fernet().decrypt(token_encrypted.encode("ascii"))
    except InvalidToken as exc:
        raise ReconnectNeeded(
            "The stored Google token can't be read (did TOKEN_ENCRYPTION_KEY change?). "
            "Connect Google again."
        ) from exc
    data: dict[str, str] = json.loads(raw)
    return TokenSet(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_at=datetime.fromisoformat(data["expires_at"]),
        scopes=data["scopes"],
    )


# --- HTTP ------------------------------------------------------------------------------------

_transport: httpx.AsyncBaseTransport | None = None


@contextmanager
def use_transport(transport: httpx.AsyncBaseTransport) -> Iterator[None]:
    """Send every Google request (OAuth and Calendar) through `transport` (tests)."""
    global _transport
    previous, _transport = _transport, transport
    try:
        yield
    finally:
        _transport = previous


def http_client(headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    if _transport is None and get_settings().app_env == "test":
        raise RuntimeError("Tests must not call Google: wrap the test in use_transport(...)")
    return httpx.AsyncClient(transport=_transport, timeout=TIMEOUT_SECONDS, headers=headers)


def error_detail(response: httpx.Response) -> str:
    """Google's error code and description, without echoing anything secret."""
    try:
        body: Any = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    error: Any = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):  # Calendar API: {"error": {"code", "message", "status"}}
        return f"HTTP {response.status_code}: {error.get('message', '')}".rstrip(": ")
    if isinstance(error, str):  # OAuth: {"error": "...", "error_description": "..."}
        description = body.get("error_description") or ""
        return f"{error}: {description}".rstrip(": ")
    return f"HTTP {response.status_code}"


async def _token_request(form: dict[str, str]) -> dict[str, Any]:
    try:
        async with http_client() as http:
            response = await http.post(TOKEN_URL, data=form)
    except httpx.HTTPError as exc:
        raise GoogleError(f"Can't reach Google ({type(exc).__name__})") from exc
    if response.status_code == 400 and '"invalid_grant"' in response.text:
        raise ReconnectNeeded(
            f"Google no longer accepts the saved access ({error_detail(response)}). "
            "Connect Google again."
        )
    if response.status_code != 200:
        raise GoogleError(f"Google refused the token request ({error_detail(response)})")
    data: dict[str, Any] = response.json()
    return data


# --- the flow --------------------------------------------------------------------------------


def new_pkce() -> tuple[str, str]:
    """A PKCE (verifier, S256 challenge) pair."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorization_url(*, redirect_uri: str, state: str, challenge: str) -> str:
    client_id = _require_config()[0]
    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": CALENDAR_SCOPE,
        "access_type": "offline",  # a refresh token, so the app keeps working
        "prompt": "consent",  # ... every time, even when access was granted before
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(query)}"


def _expires(now: datetime, data: dict[str, Any]) -> datetime:
    return now + timedelta(seconds=int(data.get("expires_in", 3600)))


async def exchange_code(*, code: str, verifier: str, redirect_uri: str, now: datetime) -> TokenSet:
    client_id, client_secret, _ = _require_config()
    data = await _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
        }
    )
    refresh_token = data.get("refresh_token")
    if not refresh_token:
        raise GoogleError("Google sent no refresh token. Try Connect Google again.")
    return TokenSet(
        access_token=data["access_token"],
        refresh_token=refresh_token,
        expires_at=_expires(now, data),
        scopes=data.get("scope", ""),
    )


async def refresh(tokens: TokenSet, *, now: datetime) -> TokenSet:
    client_id, client_secret, _ = _require_config()
    data = await _token_request(
        {
            "grant_type": "refresh_token",
            "refresh_token": tokens.refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        }
    )
    return replace(
        tokens,
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token") or tokens.refresh_token,
        expires_at=_expires(now, data),
        scopes=data.get("scope") or tokens.scopes,
    )


async def revoke(tokens: TokenSet) -> bool:
    """Ask Google to forget the grant. Best effort: False if Google couldn't be told."""
    try:
        async with http_client() as http:
            response = await http.post(REVOKE_URL, data={"token": tokens.refresh_token})
    except httpx.HTTPError:
        return False
    return response.status_code == 200
