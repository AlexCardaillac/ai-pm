"""The stored Google connection (one row, id 1) and the pending OAuth handshakes."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class GoogleCredential(Base):
    __tablename__ = "google_credentials"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("status IN ('connected', 'needs_reconnect')", name="status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    # Fernet token of the JSON {refresh_token, access_token, expires_at} (TOKEN_ENCRYPTION_KEY).
    token_encrypted: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(Text)  # space-separated, as Google returns them
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OAuthState(Base):
    """One started connect: the `state` Google sends back, and its PKCE verifier. Used once,
    and only within STATE_TTL (service.py)."""

    __tablename__ = "google_oauth_states"

    state: Mapped[str] = mapped_column(String(100), primary_key=True)
    code_verifier: Mapped[str] = mapped_column(String(200))
    redirect_uri: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
