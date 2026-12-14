"""Agent setup: tool discovery checks, the system prompt and approval descriptions."""

from datetime import date

import pytest
from fastmcp import FastMCP

from app.config import get_settings
from app.core.agent import (
    SYSTEM_PROMPT,
    AgentRuntime,
    AgentSetupError,
    discover_tools,
    render_system_prompt,
)
from app.core.features import Feature


def server(name: str, *tools: str) -> FastMCP:
    mcp = FastMCP(name)
    for tool in tools:

        def fn() -> str:
            return "ok"

        mcp.tool(fn, name=tool)
    return mcp


async def test_tools_from_all_features_are_discovered() -> None:
    a = Feature(name="a", mcp=server("a", "list_a"))
    b = Feature(name="b", mcp=server("b", "send_b"), requires_approval=frozenset({"send_b"}))
    tools = await discover_tools([a, b], {"a": a.mcp, "b": b.mcp})  # type: ignore[dict-item]
    assert sorted(t.name for t in tools) == ["list_a", "send_b"]


async def test_two_features_with_the_same_tool_name_fail_clearly() -> None:
    a = Feature(name="a", mcp=server("a", "list"))
    b = Feature(name="b", mcp=server("b", "list"))
    with pytest.raises(AgentSetupError, match="'list' is defined by both 'a' and 'b'"):
        await discover_tools([a, b], {"a": a.mcp, "b": b.mcp})  # type: ignore[dict-item]


async def test_a_gated_tool_that_does_not_exist_fails_clearly() -> None:
    a = Feature(name="a", mcp=server("a", "delete_thing"), requires_approval=frozenset({"delet"}))
    with pytest.raises(AgentSetupError, match=r"requires approval for \['delet'\]"):
        await discover_tools([a], {"a": a.mcp})  # type: ignore[dict-item]


def test_the_system_prompt_gets_the_date_name_timezone_and_snippets() -> None:
    prompt = render_system_prompt(
        "Hi $owner_name. Today is $weekday $today. Timezone: $timezone.",
        owner_name="Alex",
        today=date(2026, 12, 4),
        timezone="Australia/Sydney",
        snippets=["Tasks: use the tools.  "],
    )
    assert prompt == (
        "Hi Alex. Today is Friday 2026-12-04. Timezone: Australia/Sydney.\n\nTasks: use the tools."
    )


def test_the_system_prompt_says_a_rejected_action_did_not_happen() -> None:
    template = SYSTEM_PROMPT.read_text(encoding="utf-8")
    assert "A rejected action did not happen" in template
    assert "Never describe a rejected action as done" in template


async def test_approval_descriptions_fall_back_to_the_call() -> None:
    async def broken(name: str, args: object) -> str | None:
        raise RuntimeError("db down")

    feature = Feature(name="a", requires_approval=frozenset({"send"}), describe_action=broken)
    runtime = AgentRuntime([feature], get_settings())
    assert await runtime.describe_action("send", {"to": "x"}) == "send(to='x')"
    assert await runtime.describe_action("other", {}) == "other()"
