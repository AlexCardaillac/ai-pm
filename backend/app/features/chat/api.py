"""REST and SSE adapter for chat threads and approvals. Mounted under /api behind the cookie.

POST .../messages and .../resume answer with a `text/event-stream` (docs/PLAN.md, Chat stream
events). The run continues on the server if the client disconnects (chat.runs).
"""

from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette import EventSourceResponse

from app.config import get_settings
from app.core.agent import AgentRuntime
from app.core.clock import owner_today
from app.core.routing import RunContext, choose_route
from app.db import get_session
from app.features.chat import service, titles
from app.features.chat.runs import Emit, RunFlags, RunManager, RunRequest, execute_run
from app.features.chat.schemas import (
    ApprovalOut,
    ChatEvent,
    ChatStreamEvent,
    MessageIn,
    ResumeIn,
    ThreadCreate,
    ThreadMessages,
    ThreadOut,
    ThreadRename,
    UsageOut,
)
from app.features.chat.stream import chat_messages


class ChatStream(EventSourceResponse):
    """EventSourceResponse with a class-level media type, so OpenAPI documents the events
    under text/event-stream."""

    media_type = "text/event-stream"


KEEPALIVE_SECONDS = 15
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
STREAM_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "model": ChatStreamEvent,
        "description": "Server-sent events: `event: <name>` and a JSON `data:` line each",
    }
}


def chat_date() -> date:
    """The owner's current date; tests override this dependency to fix the clock."""
    return owner_today()


def get_runtime(request: Request) -> AgentRuntime:
    return request.app.state.agent


def get_runs(request: Request) -> RunManager:
    state = request.app.state
    if not hasattr(state, "chat_runs"):
        state.chat_runs = RunManager()
    return state.chat_runs


SessionDep = Annotated[AsyncSession, Depends(get_session)]
RuntimeDep = Annotated[AgentRuntime, Depends(get_runtime)]
RunsDep = Annotated[RunManager, Depends(get_runs)]
TodayDep = Annotated[date, Depends(chat_date)]

router = APIRouter(tags=["chat"])


def _with_running(thread: ThreadOut, flags: RunFlags) -> ThreadOut:
    return thread.model_copy(
        update={"running": thread.id in flags.running, "titling": thread.id in flags.titling}
    )


async def _sse(events: AsyncIterator[ChatEvent]) -> AsyncIterator[dict[str, str]]:
    async for event in events:
        yield {"event": event.event, "data": event.data.model_dump_json()}


def _stream(events: AsyncIterator[ChatEvent]) -> ChatStream:
    return ChatStream(_sse(events), ping=KEEPALIVE_SECONDS, headers=SSE_HEADERS)


@router.post("/chat/threads", status_code=201)
async def create_thread(session: SessionDep, body: ThreadCreate | None = None) -> ThreadOut:
    return await service.create_thread(session, body.title if body else None)


@router.get("/chat/threads")
async def list_threads(session: SessionDep, runs: RunsDep) -> list[ThreadOut]:
    """Threads, most recently active first."""
    flags = runs.flags()  # before the read (RunManager.flags)
    return [_with_running(t, flags) for t in await service.list_threads(session)]


@router.patch("/chat/threads/{thread_id}")
async def rename_thread(
    thread_id: UUID, body: ThreadRename, session: SessionDep, runs: RunsDep
) -> ThreadOut:
    """Rename a thread. The owner's title is never replaced by a generated one."""
    flags = runs.flags()
    return _with_running(await service.rename_thread(session, thread_id, body.title), flags)


@router.delete("/chat/threads/{thread_id}", status_code=204)
async def delete_thread(
    thread_id: UUID, session: SessionDep, runtime: RuntimeDep, runs: RunsDep
) -> Response:
    """Delete a thread: its messages, and any action waiting for approval. Usage records stay.
    409 while the assistant is answering in it."""
    runs.reserve(thread_id)  # no run can start while the thread is being deleted
    try:
        await service.get_thread(session, thread_id)  # 404 before touching the checkpoint
        # Checkpoint first: if the row delete then fails, the (empty) chat is still listed and
        # can be deleted again, instead of leaving history no thread points to.
        await runtime.delete_history(str(thread_id))
        await service.delete_thread(session, thread_id)
    finally:
        runs.release(thread_id)
    return Response(status_code=204)


@router.get("/chat/threads/{thread_id}/messages")
async def thread_messages(
    thread_id: UUID, session: SessionDep, runtime: RuntimeDep, runs: RunsDep
) -> ThreadMessages:
    """The thread and its history, with each assistant message's tool calls."""
    flags = runs.flags()  # before the reads (RunManager.flags)
    thread = await service.get_thread(session, thread_id)
    history = await runtime.history(str(thread_id))
    return ThreadMessages(thread=_with_running(thread, flags), messages=chat_messages(history))


@router.post(
    "/chat/threads/{thread_id}/messages",
    response_class=ChatStream,
    responses=STREAM_RESPONSES,
)
async def send_message(
    thread_id: UUID,
    body: MessageIn,
    session: SessionDep,
    runtime: RuntimeDep,
    runs: RunsDep,
    today: TodayDep,
) -> ChatStream:
    """Send a message and stream the agent's answer. 409 while a run or approval is pending."""
    settings = get_settings()
    runs.reserve(thread_id)
    try:
        wants_title = await service.note_message(session, thread_id, body.text)
        usage = await service.usage_today(
            session,
            today=today,
            planning_model=runtime.planning_model_name,
            planning_quota=settings.planning_daily_quota,
        )
    except BaseException:
        runs.release(thread_id)
        raise
    decision = choose_route(
        body.text,
        plan_chip=body.plan,
        planning_used=usage.planning_used,
        planning_quota=settings.planning_daily_quota,
    )
    request = RunRequest(
        thread_id=thread_id,
        input={"messages": [{"role": "user", "content": body.text}]},
        context=RunContext(route=decision.route, today=today, notice=decision.notice),
        route_reason=decision.reason,
        resumed=False,
    )

    async def job(emit: Emit) -> None:
        outcome = await execute_run(runtime, request, emit)
        # After a failed run the trimmed message stays; the next good run generates the title.
        if wants_title and outcome in ("done", "approval"):
            runs.start_titling(thread_id, lambda: titles.generate_title(runtime, thread_id))

    return _stream(runs.launch(thread_id, job))


@router.post(
    "/chat/threads/{thread_id}/resume",
    response_class=ChatStream,
    responses=STREAM_RESPONSES,
)
async def resume(
    thread_id: UUID,
    body: ResumeIn,
    session: SessionDep,
    runtime: RuntimeDep,
    runs: RunsDep,
    today: TodayDep,
) -> ChatStream:
    """Approve or reject the paused actions (one decision each, in order) and stream the rest
    of the run. The first device to answer wins; others get 409."""
    runs.reserve(thread_id)
    try:
        route = await service.resolve_pending(session, thread_id, body.decisions)
    except BaseException:
        runs.release(thread_id)
        raise
    decisions = [
        {"type": "approve"}
        if d.type == "approve"
        else {"type": "reject", "message": d.message or "The owner declined this action."}
        for d in body.decisions
    ]
    request = RunRequest(
        thread_id=thread_id,
        input=Command(resume={"decisions": decisions}),
        context=RunContext(route=route, today=today),
        route_reason="resume",
        resumed=True,
    )
    return _stream(runs.launch(thread_id, lambda emit: execute_run(runtime, request, emit)))


@router.get("/approvals")
async def list_approvals(session: SessionDep) -> list[ApprovalOut]:
    """Actions waiting for approval, across all threads (target of the approval push)."""
    return await service.list_approvals(session)


@router.get("/chat/usage")
async def usage(session: SessionDep, runtime: RuntimeDep, today: TodayDep) -> UsageOut:
    """Today's model requests and tokens, so free-tier limits are visible."""
    return await service.usage_today(
        session,
        today=today,
        planning_model=runtime.planning_model_name,
        planning_quota=get_settings().planning_daily_quota,
    )
