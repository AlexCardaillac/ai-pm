"""Which model answers a run (docs/PLAN.md, Model routing).

`choose_route` decides once per run, deterministically, before the first model call:
the Plan chip and planning-style words go to the planning model, everything else to the
routine model. When the planning model's daily quota is used up, the run goes to the
routine model and the reply starts with a notice.

`RoutingMiddleware` applies the decision to every model call in the run and handles rate
limits: planning -> routine (with the notice) -> fallback provider, if one is configured.
It also counts calls and tokens per model for `agent.run_completed`.

LangChain's own ModelRouterMiddleware asks a classifier model to choose, which costs an
extra call per run and isn't deterministic, so this module does it in code (DECISIONS.md).
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, override

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage
from langgraph.config import get_stream_writer

from app.core.llm import ModelSet, NamedModel

type Route = Literal["routine", "planning"]

PLANNING_QUOTA_NOTICE = "Planning quota used up today, so this plan comes from the lighter model."

_PLANNING_WORDS = re.compile(
    r"\b(plan|plans|planning|schedul\w*|prioriti[sz]\w*|reorgani[sz]\w*|this week|next week)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str  # "plan chip", "keyword: plan", "planning quota used" or "default"
    notice: str | None = None


def choose_route(
    text: str, *, plan_chip: bool, planning_used: int, planning_quota: int
) -> RouteDecision:
    if plan_chip:
        reason = "plan chip"
    elif match := _PLANNING_WORDS.search(text):
        reason = f"keyword: {match.group(0).lower()}"
    else:
        return RouteDecision("routine", "default")
    if planning_used >= planning_quota:
        return RouteDecision("routine", "planning quota used", PLANNING_QUOTA_NOTICE)
    return RouteDecision("planning", reason)


@dataclass
class RunUsage:
    model_calls: dict[str, int] = field(default_factory=dict[str, int])
    input_tokens: int = 0
    output_tokens: int = 0

    def record(self, model_name: str, message: AIMessage | None) -> None:
        self.model_calls[model_name] = self.model_calls.get(model_name, 0) + 1
        usage = message.usage_metadata if message is not None else None
        if usage:
            self.input_tokens += usage.get("input_tokens", 0)
            self.output_tokens += usage.get("output_tokens", 0)


@dataclass
class RunContext:
    """Per-run context given to the agent (`astream(context=...)`). Mutable on purpose:
    the middleware records usage and notices here for the caller to read afterwards."""

    route: Route
    today: date
    notice: str | None = None
    usage: RunUsage = field(default_factory=RunUsage)
    notice_streamed: bool = False
    notice_prefixed: bool = False


type Handler = Callable[[ModelRequest[RunContext]], Awaitable[ModelResponse[Any]]]


def _final_message(response: ModelResponse[Any]) -> AIMessage | None:
    for message in reversed(response.result):
        if isinstance(message, AIMessage):
            return message
    return None


def _prefixed(message: AIMessage, notice: str) -> AIMessage:
    content = message.content
    if isinstance(content, str):
        new_content: str | list[Any] = f"{notice}\n\n{content}"
    else:
        new_content = [{"type": "text", "text": f"{notice}\n\n"}, *content]
    return message.model_copy(update={"content": new_content})


class RoutingMiddleware(AgentMiddleware[AgentState[Any], RunContext, Any]):
    def __init__(self, models: ModelSet) -> None:
        super().__init__()
        self.models = models

    def _chain(self, route: Route) -> list[NamedModel]:
        chain = [self.models.planning] if route == "planning" else []
        chain.append(self.models.routine)
        if self.models.fallback is not None:
            chain.append(self.models.fallback)
        return chain

    @staticmethod
    def _stream_notice(context: RunContext) -> None:
        if context.notice and not context.notice_streamed:
            context.notice_streamed = True
            get_stream_writer()({"notice": context.notice})

    @override
    async def awrap_model_call(  # pyright: ignore[reportIncompatibleMethodOverride]
        self, request: ModelRequest[RunContext], handler: Handler
    ) -> ModelResponse[Any]:
        context = request.runtime.context
        self._stream_notice(context)
        chain = self._chain(context.route)
        for index, named in enumerate(chain):
            try:
                response = await handler(request.override(model=named.model))
            except ModelRateLimitError:
                if index == len(chain) - 1:
                    raise
                if named is self.models.planning:
                    context.notice = context.notice or PLANNING_QUOTA_NOTICE
                    self._stream_notice(context)
                continue
            final = _final_message(response)
            context.usage.record(named.name, final)
            if (
                final is not None
                and not final.tool_calls
                and context.notice
                and not context.notice_prefixed
            ):
                context.notice_prefixed = True
                notice = context.notice
                result = [_prefixed(final, notice) if m is final else m for m in response.result]
                response = ModelResponse(
                    result=result, structured_response=response.structured_response
                )
            return response
        raise AssertionError("unreachable: the chain always has the routine model")
