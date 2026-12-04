from datetime import datetime

from pydantic import BaseModel, Field


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class SubscriptionIn(BaseModel):
    """The browser's `PushSubscription.toJSON()`."""

    endpoint: str = Field(min_length=10, max_length=2000, pattern=r"^https://")
    keys: SubscriptionKeys


class SubscriptionRemove(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2000)


class SubscriptionOut(BaseModel):
    id: int
    user_agent: str
    created_at: datetime
    last_success_at: datetime | None


class VapidKeyOut(BaseModel):
    public_key: str = Field(description="applicationServerKey for pushManager.subscribe()")


class PushResult(BaseModel):
    sent: int = Field(description="Devices that accepted the push")
    failed: int
    removed: int = Field(description="Expired subscriptions deleted (HTTP 404/410)")
