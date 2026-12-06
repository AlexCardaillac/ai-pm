"""A fake Google for the OAuth and Calendar endpoints, served through httpx.MockTransport.

`fake_google` routes every Google request of the test to `FakeGoogle`; nothing reaches the
network (oauth.http_client refuses to, in tests, without this override).
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from app.features.chat.tests.conftest import chat, script  # noqa: F401 (agent test fixtures)
from app.features.google import oauth
from app.features.google.client import EVENTS_URL

ACCESS = "ya29.fake-access"
REFRESH = "1//fake-refresh"


@dataclass
class FakeGoogle:
    scope: str = oauth.CALENDAR_SCOPE
    token_error: str | None = None  # e.g. "invalid_grant"
    calendar_status: int = 200
    pages: list[list[dict[str, Any]]] = field(default_factory=lambda: [[]])
    requests: list[httpx.Request] = field(default_factory=list[httpx.Request])
    issued: int = 0

    def form(self, request: httpx.Request) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}

    def calls(self, url: str) -> list[httpx.Request]:
        return [r for r in self.requests if str(r.url).split("?")[0] == url]

    def _token(self, request: httpx.Request) -> httpx.Response:
        if self.token_error:
            return httpx.Response(400, json={"error": self.token_error, "error_description": "x"})
        self.issued += 1
        body: dict[str, Any] = {
            "access_token": f"{ACCESS}-{self.issued}",
            "expires_in": 3599,
            "scope": self.scope,
            "token_type": "Bearer",
        }
        if self.form(request)["grant_type"] == "authorization_code":
            body["refresh_token"] = REFRESH
        return httpx.Response(200, json=body)

    def _events(self, request: httpx.Request) -> httpx.Response:
        if self.calendar_status != 200:
            message = {
                "error": {
                    "code": self.calendar_status,
                    "message": "Request had invalid credentials.",
                }
            }
            return httpx.Response(self.calendar_status, json=message)
        if request.method == "POST":
            body = json.loads(request.content)
            created = {"id": "new-1", "status": "confirmed", "htmlLink": "https://cal/1", **body}
            return httpx.Response(200, json=created)
        page = int(request.url.params.get("pageToken", "0"))
        data: dict[str, Any] = {"items": self.pages[page]}
        if page + 1 < len(self.pages):
            data["nextPageToken"] = str(page + 1)
        return httpx.Response(200, json=data)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url).split("?")[0]
        if url == oauth.TOKEN_URL:
            return self._token(request)
        if url == oauth.REVOKE_URL:
            return httpx.Response(200)
        if url == EVENTS_URL:
            return self._events(request)
        return httpx.Response(404)


@pytest.fixture
def fake_google() -> Iterator[FakeGoogle]:
    google = FakeGoogle()
    with oauth.use_transport(httpx.MockTransport(google.handler)):
        yield google
