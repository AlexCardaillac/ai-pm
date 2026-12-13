"""Single-user auth: password -> signed session cookie, plus the CSRF origin check.

- The password is checked against an argon2 hash (`APP_PASSWORD_HASH`, from `just hash-password`).
- The session is a signed cookie (`SESSION_SECRET`): httpOnly, SameSite=Strict, Secure in
  production, valid 30 days (refreshed on each response).
- Login is limited to 5 attempts a minute per client.
- State-changing /api requests must carry an allowed `Origin` and, if they have a body,
  be JSON (docs/PLAN.md, Security).

Run `python -m app.auth hash` to hash a password, `python -m app.auth secret` for a secret,
`python -m app.auth mcp-token` for an MCP bearer token.
"""

import getpass
import secrets
import sys
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Annotated, Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings, get_settings
from app.core.errors import AppError, TooManyRequests, Unauthorized, error_response

SESSION_COOKIE = "aipm_session"
SESSION_MAX_AGE = 30 * 24 * 3600
LOGIN_ATTEMPTS_PER_MINUTE = 5
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError, InvalidHashError:
        return False


class RateLimiter:
    """At most `limit` hits per key within `window` seconds (in memory, one process)."""

    def __init__(
        self, limit: int, window: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str) -> bool:
        """Record an attempt; return False if it exceeds the limit."""
        now = self.clock()
        hits = self._hits[key]
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


class AuthStatus(BaseModel):
    authenticated: Literal[True] = True


class Me(AuthStatus):
    timezone: str = Field(description="The owner's IANA timezone, for client-side date parsing")


def _limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.login_limiter
    return limiter


async def require_auth(request: Request) -> None:
    """Dependency for every /api route except login and health."""
    if request.session.get("auth") is not True:
        raise Unauthorized("Log in first")


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthStatus:
    client = request.client.host if request.client else "unknown"
    if not _limiter(request).hit(client):
        raise TooManyRequests("Too many login attempts. Wait a minute and try again.")
    if settings.app_password_hash is None:
        raise AppError(
            "Login is not configured: set APP_PASSWORD_HASH (just hash-password)",
            code="auth_not_configured",
        )
    if not verify_password(settings.app_password_hash.get_secret_value(), body.password):
        raise Unauthorized("Wrong password", code="wrong_password")
    request.session.clear()
    request.session["auth"] = True
    return AuthStatus()


@router.post("/logout", status_code=204)
async def logout(request: Request) -> Response:
    request.session.clear()
    return Response(status_code=204)


@router.get("/me", dependencies=[Depends(require_auth)])
async def me() -> Me:
    return Me(timezone=get_settings().timezone)


class CSRFMiddleware:
    """Reject state-changing /api requests from other origins or with non-JSON bodies."""

    def __init__(self, app: ASGIApp, allowed_origins: frozenset[str]) -> None:
        self.app = app
        self.allowed_origins = allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        if not path.startswith("/api/"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        origin = headers.get("origin", "").rstrip("/")
        if origin not in self.allowed_origins:
            response = error_response(403, "bad_origin", "Request origin is not allowed")
            await response(scope, receive, send)
            return
        has_body = headers.get("content-length", "0") != "0" or "transfer-encoding" in headers
        content_type = headers.get("content-type", "").split(";")[0].strip().lower()
        if has_body and content_type != "application/json":
            response = error_response(415, "unsupported_media_type", "Send JSON")
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def install_auth(app: FastAPI, settings: Settings) -> None:
    """Session cookie, CSRF check and the login limiter. Call before adding routes."""
    app.state.login_limiter = RateLimiter(LOGIN_ATTEMPTS_PER_MINUTE, 60.0)
    # Starlette runs the last-added middleware first: CSRF checks before the session loads.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value(),
        session_cookie=SESSION_COOKIE,
        max_age=SESSION_MAX_AGE,
        same_site="strict",
        https_only=settings.secure_cookies,
    )
    app.add_middleware(CSRFMiddleware, allowed_origins=settings.allowed_origins)


def _cli(argv: list[str], ask: Callable[[str], str] = getpass.getpass) -> int:
    command = argv[0] if argv else ""
    if command == "hash":
        password = ask("New password: ")
        if not password or password != ask("Repeat: "):
            print("Passwords are empty or don't match.", file=sys.stderr)
            return 1
        # Single quotes: the hash contains `$`, which docker compose and dotenv would expand.
        print(f"APP_PASSWORD_HASH='{hash_password(password)}'")
        return 0
    if command == "secret":
        print(f"SESSION_SECRET='{secrets.token_urlsafe(48)}'")
        return 0
    if command == "mcp-token":
        print(f"MCP_TOKEN='{secrets.token_urlsafe(32)}'")
        return 0
    print("usage: python -m app.auth hash|secret|mcp-token", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
