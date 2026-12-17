"""The agent: the tutorial's part2/agent.py, with tools from the enabled features' MCP
servers, memory in Postgres and a model chosen per run (core.routing).

`AgentRuntime` builds the LangGraph agent on first use and keeps it for the app's life:
tool discovery needs the MCP servers to be serving, which they aren't during startup.
"""

import asyncio
import warnings
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from string import Template
from typing import Any

from langchain.agents import create_agent  # pyright: ignore[reportUnknownVariableType]
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    InterruptOnConfig,
    ModelCallLimitMiddleware,
    ModelRequest,
    SummarizationMiddleware,
    dynamic_prompt,
)
from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]

from app.config import Settings
from app.core.checkpoints import close_saver, open_saver
from app.core.features import Feature
from app.core.llm import ModelSet, build_models
from app.core.mcp import McpTarget, http_targets
from app.core.routing import RoutingMiddleware, RunContext

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message=".*langchain.mcp.*beta")
    from langchain.mcp import MCPAdapter

SYSTEM_PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "system.md"
RUN_MODEL_CALL_LIMIT = 12
SUMMARIZE_AFTER_MESSAGES = 30
KEEP_AFTER_SUMMARY = 20
APPROVAL_DECISIONS: list[Any] = ["approve", "reject"]  # Edit comes in M5 (DECISIONS.md)

type AgentGraph = CompiledStateGraph[Any, RunContext, Any, Any]


class AgentSetupError(RuntimeError):
    """The agent can't be built (tool name clash, unknown gated tool, MCP unreachable)."""


def render_system_prompt(
    template: str, *, owner_name: str, today: date, timezone: str, snippets: Sequence[str]
) -> str:
    prompt = Template(template).substitute(
        owner_name=owner_name,
        weekday=f"{today:%A}",
        today=today.isoformat(),
        timezone=timezone,
    )
    return "\n\n".join([prompt.strip(), *(s.strip() for s in snippets)])


def approval_policy(features: Sequence[Feature]) -> dict[str, Feature]:
    """Tool name -> the feature that requires approval for it."""
    return {name: f for f in features for name in sorted(f.requires_approval)}


async def discover_tools(
    features: Sequence[Feature], targets: Mapping[str, McpTarget]
) -> list[BaseTool]:
    """Each feature's MCP tools, unprefixed. Names must be unique across features, and every
    gated tool must exist, so a typo can't silently skip an approval."""
    tools: list[BaseTool] = []
    owner: dict[str, str] = {}
    for feature in features:
        target = targets.get(feature.name)
        if target is None:
            continue
        try:
            found = await MCPAdapter(target).list_tools()
        except Exception as exc:
            raise AgentSetupError(f"Can't reach the {feature.name} MCP server: {exc}") from exc
        for tool in found:
            if tool.name in owner:
                raise AgentSetupError(
                    f"Tool {tool.name!r} is defined by both {owner[tool.name]!r} and "
                    f"{feature.name!r}. Rename one of them."
                )
            owner[tool.name] = feature.name
        missing = feature.requires_approval - {t.name for t in found}
        if missing:
            raise AgentSetupError(
                f"Feature {feature.name!r} requires approval for {sorted(missing)}, "
                f"but its MCP server has no such tool."
            )
        tools.extend(found)
    return tools


class AgentRuntime:
    def __init__(
        self,
        features: Sequence[Feature],
        settings: Settings,
        *,
        models: ModelSet | None = None,
        targets: Mapping[str, McpTarget] | None = None,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        self.features = list(features)
        self.settings = settings
        self._models = models
        self._targets = targets
        self._checkpointer = checkpointer
        self._owns_checkpointer = checkpointer is None
        self._graph: AgentGraph | None = None
        self._lock = asyncio.Lock()
        self.policy = approval_policy(self.features)

    @property
    def planning_model_name(self) -> str:
        """The name usage is counted under, without building the models."""
        if self._models is not None:
            return self._models.planning.name
        return (
            "fake-planning" if self.settings.agent_fake_model else self.settings.llm_planning_model
        )

    @property
    def models(self) -> ModelSet:
        if self._models is None:
            self._models = build_models(self.settings)
        return self._models

    async def _saver(self) -> BaseCheckpointSaver[Any]:
        if self._checkpointer is None:
            self._checkpointer = await open_saver(self.settings.database_url)
        return self._checkpointer

    async def history(self, thread_id: str) -> list[BaseMessage]:
        """A thread's saved messages. Reads the checkpoint only: works without a model key."""
        async with self._lock:
            saver = await self._saver()
        saved = await saver.aget_tuple({"configurable": {"thread_id": thread_id}})
        if saved is None:
            return []
        messages: Any = saved.checkpoint["channel_values"].get("messages", [])
        return [m for m in messages if isinstance(m, BaseMessage)]

    async def delete_history(self, thread_id: str) -> None:
        """Delete a thread's checkpoints and pending writes. Works without a model key."""
        async with self._lock:
            saver = await self._saver()
        await saver.adelete_thread(thread_id)

    async def graph(self) -> AgentGraph:
        async with self._lock:
            if self._graph is None:
                self._graph = await self._build()
            return self._graph

    async def _build(self) -> AgentGraph:
        models = self.models
        targets = self._targets
        if targets is None:
            targets = http_targets(
                self.features,
                base_url=self.settings.mcp_base_url,
                token=self.settings.mcp_token.get_secret_value(),
            )
        tools = await discover_tools(self.features, targets)
        checkpointer = await self._saver()

        template = SYSTEM_PROMPT.read_text(encoding="utf-8")
        snippets = [f.prompt_snippet for f in self.features if f.prompt_snippet]
        settings = self.settings

        @dynamic_prompt
        def system_prompt(request: ModelRequest[RunContext]) -> str:  # pyright: ignore[reportUnusedFunction]
            context = request.runtime.context
            return render_system_prompt(
                template,
                owner_name=settings.owner_name,
                today=context.today,
                timezone=settings.timezone,
                snippets=snippets,
            )

        interrupt_on: dict[str, bool | InterruptOnConfig] = {
            name: InterruptOnConfig(allowed_decisions=APPROVAL_DECISIONS) for name in self.policy
        }
        middleware: list[AgentMiddleware[Any, Any, Any]] = [
            system_prompt,
            SummarizationMiddleware(
                model=models.routine.model,
                trigger=("messages", SUMMARIZE_AFTER_MESSAGES),
                keep=("messages", KEEP_AFTER_SUMMARY),
            ),
            ModelCallLimitMiddleware(run_limit=RUN_MODEL_CALL_LIMIT, exit_behavior="end"),
            RoutingMiddleware(models),
            HumanInTheLoopMiddleware(interrupt_on=interrupt_on),
        ]
        return create_agent(
            models.routine.model,
            tools,
            middleware=middleware,
            context_schema=RunContext,
            checkpointer=checkpointer,
        )

    async def describe_action(self, name: str, args: Mapping[str, Any]) -> str:
        """One line for the approval card, from the owning feature when it can say more."""
        feature = self.policy.get(name)
        if feature is not None and feature.describe_action is not None:
            try:
                described = await feature.describe_action(name, args)
            except Exception:
                described = None
            if described:
                return described
        shown = ", ".join(f"{key}={value!r}" for key, value in args.items())
        return f"{name}({shown})"

    async def aclose(self) -> None:
        if self._owns_checkpointer and self._checkpointer is not None:
            await close_saver(self._checkpointer)  # pyright: ignore[reportArgumentType]
            self._checkpointer = None
            self._graph = None
