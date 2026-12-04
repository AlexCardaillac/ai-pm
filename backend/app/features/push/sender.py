"""Sending one push to one browser. `WebPushSender` talks to the push services (FCM, Apple,
Mozilla) with VAPID; tests swap in a fake with `use_sender`."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

import aiohttp
from pywebpush import WebPushException, webpush_async  # pyright: ignore[reportMissingTypeStubs]

from app.config import get_settings
from app.core.errors import AppError

TIMEOUT_SECONDS = 10.0
TTL_SECONDS = {"approval": 6 * 3600, "info": 12 * 3600}


class PushNotConfigured(AppError):
    status_code = 503
    code = "push_not_configured"


@dataclass(frozen=True)
class PushMessage:
    title: str
    body: str
    url: str
    tag: str
    ttl: int

    def payload(self) -> str:
        """What the service worker's `push` handler reads (frontend/src/sw.ts)."""
        return json.dumps(
            {"title": self.title, "body": self.body, "url": self.url, "tag": self.tag}
        )


@dataclass(frozen=True)
class Target:
    endpoint: str
    p256dh: str
    auth: str


@dataclass(frozen=True)
class SendOutcome:
    ok: bool
    gone: bool = False  # 404/410: the subscription expired or was revoked; delete it
    error: str | None = None


class PushSender(Protocol):
    async def send(self, target: Target, message: PushMessage) -> SendOutcome: ...


class WebPushSender:
    def __init__(self, private_key: str, subject: str) -> None:
        self._private_key = private_key
        self._subject = subject

    async def send(self, target: Target, message: PushMessage) -> SendOutcome:
        info = {"endpoint": target.endpoint, "keys": {"p256dh": target.p256dh, "auth": target.auth}}
        try:
            await webpush_async(
                subscription_info=info,  # pyright: ignore[reportArgumentType]
                data=message.payload(),
                vapid_private_key=self._private_key,
                vapid_claims={"sub": self._subject},
                ttl=message.ttl,
                timeout=TIMEOUT_SECONDS,
                headers={"Urgency": "high" if message.ttl == TTL_SECONDS["approval"] else "normal"},
            )
        except WebPushException as exc:
            status = exc.status_code
            return SendOutcome(
                ok=False, gone=status in (404, 410), error=f"HTTP {status}: {exc.message}"
            )
        except (aiohttp.ClientError, TimeoutError) as exc:
            return SendOutcome(ok=False, error=f"{type(exc).__name__}: {exc}")
        return SendOutcome(ok=True)


_override: PushSender | None = None


def configured() -> bool:
    settings = get_settings()
    return bool(settings.vapid_public_key and settings.vapid_private_key and settings.vapid_subject)


def vapid_public_key() -> str:
    key = get_settings().vapid_public_key
    if not key or not configured():
        raise PushNotConfigured(
            "Push isn't set up: add VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY and VAPID_SUBJECT to "
            ".env (just gen-vapid)."
        )
    return key


def get_sender() -> PushSender:
    if _override is not None:
        return _override
    vapid_public_key()  # raises if not configured
    settings = get_settings()
    assert settings.vapid_private_key is not None and settings.vapid_subject is not None
    return WebPushSender(settings.vapid_private_key.get_secret_value(), settings.vapid_subject)


@contextmanager
def use_sender(sender: PushSender) -> Iterator[None]:
    """Tests: send through `sender` instead of the real push services."""
    global _override
    previous, _override = _override, sender
    try:
        yield
    finally:
        _override = previous
