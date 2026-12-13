from dataclasses import dataclass, field

import pytest

from app.features.push.sender import PushMessage, SendOutcome, Target


@dataclass
class FakeSender:
    """Records pushes; `outcomes` maps an endpoint to its answer (default: accepted)."""

    outcomes: dict[str, SendOutcome] = field(default_factory=dict[str, SendOutcome])
    sent: list[tuple[str, PushMessage]] = field(default_factory=list[tuple[str, PushMessage]])

    async def send(self, target: Target, message: PushMessage) -> SendOutcome:
        self.sent.append((target.endpoint, message))
        return self.outcomes.get(target.endpoint, SendOutcome(ok=True))


@pytest.fixture
def fake_sender() -> FakeSender:
    return FakeSender()


def endpoint(n: int) -> str:
    return f"https://push.example.test/send/{n}"


def subscription_json(n: int) -> dict[str, object]:
    return {"endpoint": endpoint(n), "keys": {"p256dh": f"key-{n}", "auth": f"auth-{n}"}}
