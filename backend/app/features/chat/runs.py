"""Agent runs. A request starts a run and streams its events; the run itself is a background
task, so it finishes on the server (and is saved in the checkpoint) even if the phone locks
and the stream drops. One run per thread at a time.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import time as clock_time
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from langchain_core.exceptions import ModelRateLimitError
from langgraph.types import Command

from app.core.agent import AgentGraph, AgentRuntime, AgentSetupError
from app.core.clock import now_utc, owner_tz
from app.core.errors import AppError, Conflict
from app.core.routing import RunContext
from app.db import get_sessionmaker
from app.features.chat import service
from app.features.chat.schemas import (
    ApprovalAction,
    ApprovalRequiredData,
    ApprovalRequiredEvent,
    ChatEvent,
    DoneEvent,
    ErrorData,
    ErrorEvent,
    Route,
)
from app.features.chat.stream import StreamTranslator

logger = logging.getLogger(__name__)

RUN_TIMEOUT_SECONDS = 90.0
STREAM_MODES: list[Any] = ["messages", "tools", "custom"]
GEMINI_QUOTA_ZONE = ZoneInfo("America/Los_Angeles")  # Gemini's daily quotas reset at midnight PT

type Emit = Callable[[ChatEvent], None]
type Job = Callable[[Emit], Awaitable[object]]


@dataclass(frozen=True)
class RunFlags:
    running: frozenset[UUID]
    titling: frozenset[UUID]


class RunManager:
    """Tracks the running thread ids of this process and the queues their streams read."""

    def __init__(self) -> None:
        self._queues: dict[UUID, asyncio.Queue[ChatEvent | None]] = {}
        self._titling: set[UUID] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    def is_running(self, thread_id: UUID) -> bool:
        return thread_id in self._queues

    def is_titling(self, thread_id: UUID) -> bool:
        return thread_id in self._titling

    def flags(self) -> RunFlags:
        """Which threads are running or titling, now. Take it before reading the rows: a title
        saved after the read must not be paired with titling false (the app would stop asking)."""
        return RunFlags(running=frozenset(self._queues), titling=frozenset(self._titling))

    def reserve(self, thread_id: UUID) -> None:
        """Claim the thread before any await, so two requests can't both start a run."""
        if thread_id in self._queues:
            raise Conflict("The assistant is still answering in this chat", code="run_in_progress")
        self._queues[thread_id] = asyncio.Queue()

    def release(self, thread_id: UUID) -> None:
        self._queues.pop(thread_id, None)

    def launch(self, thread_id: UUID, job: Job) -> AsyncIterator[ChatEvent]:
        """Run `job` in the background (the thread must be reserved); stream its events."""
        queue = self._queues[thread_id]

        async def runner() -> None:
            try:
                await job(queue.put_nowait)
            finally:
                queue.put_nowait(None)
                self.release(thread_id)

        self._track(asyncio.create_task(runner(), name=f"chat-run-{thread_id}"))
        return _drain(queue)

    def start_titling(self, thread_id: UUID, work: Callable[[], Awaitable[None]]) -> None:
        """Generate the thread's title in the background, after its run (chat.titles). The
        thread is free meanwhile; a second request while one is going is ignored."""
        if thread_id in self._titling:
            return
        self._titling.add(thread_id)

        async def runner() -> None:
            try:
                await work()
            except Exception:
                logger.exception("Couldn't title chat thread %s", thread_id)
            finally:
                self._titling.discard(thread_id)

        self._track(asyncio.create_task(runner(), name=f"chat-title-{thread_id}"))

    def _track(self, task: asyncio.Task[None]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def wait_idle(self) -> None:
        """Wait for every run to finish (tests, shutdown)."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)


async def _drain(queue: asyncio.Queue[ChatEvent | None]) -> AsyncIterator[ChatEvent]:
    while (event := await queue.get()) is not None:
        yield event


def quota_message(now: datetime) -> str:
    reset_day = now.astimezone(GEMINI_QUOTA_ZONE).date() + timedelta(days=1)
    reset = datetime.combine(reset_day, clock_time(), tzinfo=GEMINI_QUOTA_ZONE)
    local = reset.astimezone(owner_tz())
    return (
        "The model's free quota is used up for now. Per-minute limits clear within a minute; "
        f"the daily limit resets at {local:%H:%M} your time."
    )


@dataclass(frozen=True)
class RunRequest:
    thread_id: UUID
    input: dict[str, Any] | Command[Any]
    context: RunContext
    route_reason: str
    resumed: bool


def _error(code: str, message: str) -> ErrorEvent:
    return ErrorEvent(data=ErrorData(code=code, message=message))


async def _settle(
    runtime: AgentRuntime, graph: AgentGraph, thread_id: UUID, route: Route
) -> list[ApprovalAction] | None:
    """If the run paused for approval, record the pending actions and return them."""
    state = await graph.aget_state({"configurable": {"thread_id": str(thread_id)}})
    if not state.interrupts:
        return None
    value: Any = state.interrupts[0].value
    actions = [
        ApprovalAction(
            name=str(request["name"]),
            args=dict(request["args"]),
            description=await runtime.describe_action(str(request["name"]), request["args"]),
        )
        for request in value["action_requests"]
    ]
    async with get_sessionmaker()() as session:
        await service.set_pending(session, thread_id, actions, route)
    return actions


async def execute_run(
    runtime: AgentRuntime,
    request: RunRequest,
    emit: Emit,
) -> str:
    """Run the agent, streaming its events through `emit`. Returns the outcome: "done",
    "approval", "timeout", "rate_limited" or "error"."""
    timeout = RUN_TIMEOUT_SECONDS  # read at call time, so tests can shorten it
    started = time.monotonic()
    translator = StreamTranslator()
    config: Any = {"configurable": {"thread_id": str(request.thread_id)}}
    route = request.context.route
    graph: AgentGraph | None = None
    outcome = "error"
    try:
        graph = await runtime.graph()
        async with asyncio.timeout(timeout):
            async for part in graph.astream(
                request.input,
                config,
                context=request.context,
                stream_mode=STREAM_MODES,
                version="v2",
            ):
                for event in translator.translate(part):
                    emit(event)
        actions = await _settle(runtime, graph, request.thread_id, route)
        if actions:
            emit(ApprovalRequiredEvent(data=ApprovalRequiredData(actions=actions)))
        outcome = "approval" if actions else "done"
        emit(DoneEvent())
    except TimeoutError:
        outcome = "timeout"
        emit(
            _error(
                "timeout",
                f"The assistant took longer than {timeout:.0f} seconds and was stopped. "
                "Try again, or ask for something smaller.",
            )
        )
    except ModelRateLimitError:
        outcome = "rate_limited"
        emit(_error("rate_limited", quota_message(now_utc())))
    except AppError as exc:
        emit(_error(exc.code, exc.message))
    except AgentSetupError as exc:
        emit(_error("agent_setup", str(exc)))
    except Exception as exc:
        logger.exception("Agent run failed for thread %s", request.thread_id)
        emit(_error("agent_failed", f"Something went wrong in the assistant: {exc}"))
    finally:
        await _finish(runtime, graph, request, translator, outcome, started)
    return outcome


async def _finish(
    runtime: AgentRuntime,
    graph: AgentGraph | None,
    request: RunRequest,
    translator: StreamTranslator,
    outcome: str,
    started: float,
) -> None:
    """Log usage, and after a failure keep a still-paused approval visible in /approvals."""
    try:
        if graph is not None and outcome not in ("done", "approval"):
            with suppress(Exception):
                await _settle(runtime, graph, request.thread_id, request.context.route)
        usage = request.context.usage
        async with get_sessionmaker()() as session:
            await service.record_run(
                session,
                request.thread_id,
                {
                    "route": request.context.route,
                    "route_reason": request.route_reason,
                    "resumed": request.resumed,
                    "model_calls": usage.model_calls,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "latency_ms": round((time.monotonic() - started) * 1000),
                    "tools": translator.tools_used,
                    "outcome": outcome,
                },
            )
            await service.touch_thread(session, request.thread_id)
    except Exception:
        logger.exception("Couldn't record the run for thread %s", request.thread_id)
