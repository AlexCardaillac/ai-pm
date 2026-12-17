"""Tables owned by the chat feature. Message history lives in LangGraph's checkpoint tables,
keyed by the thread id (app.core.checkpoints)."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Index, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

DEFAULT_TITLE = "New chat"


class ChatThread(Base):
    __tablename__ = "chat_threads"
    __table_args__ = (
        Index("ix_chat_threads_updated_at", "updated_at"),
        CheckConstraint("title_source IN ('auto', 'generated', 'owner')", name="title_source"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(200), default=DEFAULT_TITLE)
    # Who wrote the title: "auto" (the placeholder or the trimmed first message, waiting for a
    # generated one), "generated" (the model, after the first good run) or "owner" (renamed).
    # Only "auto" titles are ever replaced.
    title_source: Mapped[str] = mapped_column(String(20), default="auto", server_default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set while a run is paused for approval: {"actions": [...], "route": ..., "requested_at": ...}.
    # The checkpoint is the source of truth; this column makes GET /approvals one query.
    # none_as_null: clearing it writes SQL NULL, not JSON null, so IS NOT NULL works.
    pending_approval: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
