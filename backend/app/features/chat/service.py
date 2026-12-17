"""Chat threads, pending approvals and usage totals.

Each public function is one transaction and emits its events in it. Running the agent
lives in chat.runs; this module only touches the chat feature's table and core events.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_utc, owner_tz
from app.core.errors import Conflict, Invalid, NotFound
from app.core.events import emit, list_events
from app.features.chat.models import DEFAULT_TITLE, ChatThread
from app.features.chat.schemas import (
    ApprovalAction,
    ApprovalOut,
    Decision,
    PendingApproval,
    Route,
    ThreadOut,
    UsageOut,
)

if TYPE_CHECKING:
    from app.features.chat.titles import TitleResult

TITLE_LENGTH = 60
RUN_COMPLETED = "agent.run_completed"
TITLE_GENERATED = "chat.title_generated"
THREAD_DELETED = "chat.thread_deleted"


def _pending(thread: ChatThread) -> PendingApproval | None:
    if thread.pending_approval is None:
        return None
    return PendingApproval.model_validate(thread.pending_approval)


def _to_out(thread: ChatThread) -> ThreadOut:
    return ThreadOut(
        id=thread.id,
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
        pending_approval=_pending(thread),
        running=False,
        titling=False,
    )


async def _get(session: AsyncSession, thread_id: UUID, *, for_update: bool = False) -> ChatThread:
    thread = await session.get(ChatThread, thread_id, with_for_update=for_update)
    if thread is None:
        raise NotFound(f"No chat thread with id {thread_id}")
    return thread


def title_from(text: str) -> str:
    """A thread's title from its first message: the first line, cut at a word."""
    line = " ".join(text.split())
    if len(line) <= TITLE_LENGTH:
        return line or DEFAULT_TITLE
    return line[:TITLE_LENGTH].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


async def create_thread(session: AsyncSession, title: str | None = None) -> ThreadOut:
    async with session.begin():
        thread = ChatThread(title=title or DEFAULT_TITLE)
        session.add(thread)
        await session.flush()
        await session.refresh(thread)
        return _to_out(thread)


async def get_thread(session: AsyncSession, thread_id: UUID) -> ThreadOut:
    async with session.begin():
        return _to_out(await _get(session, thread_id))


async def list_threads(session: AsyncSession) -> list[ThreadOut]:
    async with session.begin():
        rows = await session.scalars(
            select(ChatThread).order_by(ChatThread.updated_at.desc(), ChatThread.id)
        )
        return [_to_out(thread) for thread in rows]


async def note_message(session: AsyncSession, thread_id: UUID, text: str) -> bool:
    """A message is about to be sent: refuse it while an approval is pending, name an
    untitled thread after it, and move the thread to the top of the list.

    Returns True while the title is still the automatic one, so a successful run should
    generate a title (chat.titles)."""
    async with session.begin():
        thread = await _get(session, thread_id, for_update=True)
        if thread.pending_approval is not None:
            raise Conflict(
                "Approve or reject the paused action before sending a new message",
                code="approval_pending",
            )
        if thread.title_source == "auto" and thread.title == DEFAULT_TITLE:
            thread.title = title_from(text)
        thread.updated_at = now_utc()
        return thread.title_source == "auto"


def _clean(title: str) -> str:
    return " ".join(title.split())


async def rename_thread(session: AsyncSession, thread_id: UUID, title: str) -> ThreadOut:
    """The owner's title: never replaced by a generated one. Doesn't reorder the list."""
    title = _clean(title)
    if not title:
        raise Invalid("A chat needs a title", code="blank_title")
    async with session.begin():
        thread = await _get(session, thread_id, for_update=True)
        thread.title = title[:200]
        thread.title_source = "owner"
        return _to_out(thread)


async def record_title(session: AsyncSession, thread_id: UUID, result: TitleResult) -> None:
    """Log the title request's usage, and use its title if the thread still has an automatic
    one: an owner's rename, or a thread deleted meanwhile, wins."""
    async with session.begin():
        if result.model_calls:
            await emit(
                session,
                TITLE_GENERATED,
                entity_type="chat_thread",
                entity_id=str(thread_id),
                payload={
                    "thread_id": str(thread_id),
                    "model": result.model,
                    "model_calls": result.model_calls,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                },
            )
        if result.title is None:
            return
        thread = await session.get(ChatThread, thread_id, with_for_update=True)
        if thread is not None and thread.title_source == "auto":
            thread.title = _clean(result.title)[:200]
            thread.title_source = "generated"


async def delete_thread(session: AsyncSession, thread_id: UUID) -> None:
    """Delete the thread row, and with it any pending approval. Its messages live in the
    checkpoint tables: the caller deletes those first (AgentRuntime.delete_history).
    Usage and approval events stay: they are the usage log and the audit trail."""
    async with session.begin():
        thread = await _get(session, thread_id, for_update=True)
        await session.delete(thread)
        await emit(
            session,
            THREAD_DELETED,
            entity_type="chat_thread",
            entity_id=str(thread_id),
            payload={"thread_id": str(thread_id)},
        )


async def touch_thread(session: AsyncSession, thread_id: UUID) -> None:
    async with session.begin():
        thread = await _get(session, thread_id)
        thread.updated_at = now_utc()


async def set_pending(
    session: AsyncSession, thread_id: UUID, actions: Sequence[ApprovalAction], route: Route
) -> PendingApproval:
    """The run paused for approval: record it and emit approval.requested (once)."""
    async with session.begin():
        thread = await _get(session, thread_id, for_update=True)
        if thread.pending_approval is not None:
            return PendingApproval.model_validate(thread.pending_approval)
        pending = PendingApproval(actions=list(actions), requested_at=now_utc())
        thread.pending_approval = {**pending.model_dump(mode="json"), "route": route}
        thread.updated_at = now_utc()
        await emit(
            session,
            "approval.requested",
            entity_type="chat_thread",
            entity_id=str(thread_id),
            payload={
                "thread_id": str(thread_id),
                "thread_title": thread.title,
                "actions": [a.model_dump(mode="json") for a in actions],
            },
        )
        return pending


async def resolve_pending(
    session: AsyncSession, thread_id: UUID, decisions: Sequence[Decision]
) -> Route:
    """Claim the pending approval for one resume. The row lock makes the first device win;
    a second resume gets 409. Returns the paused run's route, to resume on the same model."""
    async with session.begin():
        thread = await _get(session, thread_id, for_update=True)
        stored = thread.pending_approval
        if stored is None:
            raise Conflict(
                "Nothing is waiting for approval in this chat", code="no_pending_approval"
            )
        pending = PendingApproval.model_validate(stored)
        if len(decisions) != len(pending.actions):
            raise Invalid(
                f"Send {len(pending.actions)} decision(s), one per pending action",
                code="decision_count",
            )
        route: Route = "planning" if stored.get("route") == "planning" else "routine"
        thread.pending_approval = None
        thread.updated_at = now_utc()
        await emit(
            session,
            "approval.resolved",
            entity_type="chat_thread",
            entity_id=str(thread_id),
            payload={
                "thread_id": str(thread_id),
                "decisions": [
                    {"name": action.name, "type": decision.type}
                    for action, decision in zip(pending.actions, decisions, strict=True)
                ],
            },
        )
        return route


async def clear_pending(session: AsyncSession, thread_id: UUID) -> None:
    """The checkpoint has no interrupt any more: drop a stale pending approval."""
    async with session.begin():
        thread = await _get(session, thread_id, for_update=True)
        thread.pending_approval = None


async def list_approvals(session: AsyncSession) -> list[ApprovalOut]:
    async with session.begin():
        rows = await session.scalars(
            select(ChatThread)
            .where(ChatThread.pending_approval.is_not(None))
            .order_by(ChatThread.updated_at.desc())
        )
        approvals: list[ApprovalOut] = []
        for thread in rows:
            pending = _pending(thread)
            assert pending is not None
            approvals.append(
                ApprovalOut(
                    thread_id=thread.id,
                    thread_title=thread.title,
                    actions=pending.actions,
                    requested_at=pending.requested_at,
                )
            )
        return approvals


# --- usage ---------------------------------------------------------------------------------


async def record_run(session: AsyncSession, thread_id: UUID, payload: dict[str, Any]) -> None:
    """Emit agent.run_completed: model calls per model, tokens, latency, tools, outcome."""
    async with session.begin():
        await emit(
            session,
            RUN_COMPLETED,
            entity_type="chat_thread",
            entity_id=str(thread_id),
            payload={"thread_id": str(thread_id), **payload},
        )


def _day_start(today: date) -> datetime:
    return datetime.combine(today, time(), tzinfo=owner_tz()).astimezone(UTC)


async def usage_today(
    session: AsyncSession, *, today: date, planning_model: str, planning_quota: int
) -> UsageOut:
    """Today's totals (owner's day) from the agent.run_completed events, plus the title
    requests' model calls and tokens (they aren't runs)."""
    async with session.begin():
        events = await list_events(session, RUN_COMPLETED, since=_day_start(today))
        title_events = await list_events(session, TITLE_GENERATED, since=_day_start(today))
    calls: dict[str, int] = {}
    input_tokens = output_tokens = 0
    for event in [*events, *title_events]:
        for model, count in dict(event.payload.get("model_calls") or {}).items():
            calls[str(model)] = calls.get(str(model), 0) + int(count)
        input_tokens += int(event.payload.get("input_tokens") or 0)
        output_tokens += int(event.payload.get("output_tokens") or 0)
    return UsageOut(
        date=today,
        runs=len(events),
        model_calls=calls,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        planning_model=planning_model,
        planning_used=calls.get(planning_model, 0),
        planning_quota=planning_quota,
    )
