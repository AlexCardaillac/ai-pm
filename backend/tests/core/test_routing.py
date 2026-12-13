"""Model routing: deterministic choice per run, quota fallback and rate-limit fallbacks."""

from datetime import date
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage

from app.core.fake_llm import ScriptedChatModel
from app.core.llm import ModelSet, NamedModel
from app.core.routing import (
    PLANNING_QUOTA_NOTICE,
    RoutingMiddleware,
    RunContext,
    choose_route,
)

# --- choose_route ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Plan my week",
        "Can you help me plan the paper?",
        "I need a planning session",
        "Schedule the reviews for Thursday",
        "Prioritise my tasks",
        "prioritize these please",
        "Reorganise the banq project",
        "What should I do this week?",
        "Anything big next week?",
    ],
)
def test_planning_style_messages_go_to_the_planning_model(text: str) -> None:
    decision = choose_route(text, plan_chip=False, planning_used=0, planning_quota=18)
    assert decision.route == "planning"
    assert decision.notice is None


@pytest.mark.parametrize(
    "text",
    [
        "Add three tasks for the sonar paper",
        "What's blocked, and what should I do first today?",
        "Mark the reviewer replies done.",
        "Delete the figures task.",
        "Explain the planet task",  # "plan" only as part of other words
        "What's on today?",
        "",
    ],
)
def test_everything_else_goes_to_the_routine_model(text: str) -> None:
    decision = choose_route(text, plan_chip=False, planning_used=0, planning_quota=18)
    assert decision.route == "routine"
    assert decision.reason == "default"


def test_the_plan_chip_forces_the_planning_model() -> None:
    decision = choose_route("What's next?", plan_chip=True, planning_used=0, planning_quota=18)
    assert (decision.route, decision.reason) == ("planning", "plan chip")


def test_a_used_up_planning_quota_routes_to_routine_with_a_notice() -> None:
    decision = choose_route("Plan my week", plan_chip=False, planning_used=18, planning_quota=18)
    assert decision.route == "routine"
    assert decision.reason == "planning quota used"
    assert decision.notice == PLANNING_QUOTA_NOTICE
    below = choose_route("Plan my week", plan_chip=False, planning_used=17, planning_quota=18)
    assert below.route == "planning"


def test_the_quota_does_not_affect_routine_messages() -> None:
    decision = choose_route("Add a task", plan_chip=False, planning_used=99, planning_quota=18)
    assert decision.notice is None


# --- RoutingMiddleware ----------------------------------------------------------------------


def rate_limited() -> ModelRateLimitError:
    return ModelRateLimitError("429 RESOURCE_EXHAUSTED")


def models(
    routine: list[Any], planning: list[Any] | None = None, fallback: list[Any] | None = None
) -> ModelSet:
    return ModelSet(
        routine=NamedModel("routine-m", ScriptedChatModel(steps=routine)),
        planning=NamedModel("planning-m", ScriptedChatModel(steps=planning or [])),
        fallback=None
        if fallback is None
        else NamedModel("fallback-m", ScriptedChatModel(steps=fallback)),
    )


async def run(model_set: ModelSet, context: RunContext) -> tuple[str, list[Any]]:
    agent = create_agent(
        model_set.routine.model,
        [],
        middleware=[RoutingMiddleware(model_set)],
        context_schema=RunContext,
    )
    custom: list[Any] = []
    final = ""
    async for part in agent.astream(
        {"messages": [{"role": "user", "content": "hi"}]},
        context=context,
        stream_mode=["custom", "values"],
        version="v2",
    ):
        if part["type"] == "custom":
            custom.append(part["data"])
        else:
            data: Any = part["data"]
            final = data["messages"][-1].text
    return final, custom


def ctx(route: str = "routine", notice: str | None = None) -> RunContext:
    return RunContext(route=route, today=date(2026, 12, 4), notice=notice)  # type: ignore[arg-type]


async def test_the_routine_route_uses_the_routine_model_and_counts_usage() -> None:
    context = ctx()
    text, custom = await run(models([AIMessage("routine says hi")]), context)
    assert text == "routine says hi"
    assert custom == []
    assert context.usage.model_calls == {"routine-m": 1}
    assert (context.usage.input_tokens, context.usage.output_tokens) == (10, 5)


async def test_the_planning_route_uses_the_planning_model() -> None:
    context = ctx("planning")
    text, _ = await run(models([], planning=[AIMessage("a plan")]), context)
    assert text == "a plan"
    assert context.usage.model_calls == {"planning-m": 1}


async def test_a_rate_limited_planning_model_falls_back_to_routine_with_the_notice() -> None:
    context = ctx("planning")
    text, custom = await run(models([AIMessage("light plan")], planning=[rate_limited()]), context)
    assert text == f"{PLANNING_QUOTA_NOTICE}\n\nlight plan"
    assert custom == [{"notice": PLANNING_QUOTA_NOTICE}]
    assert context.usage.model_calls == {"routine-m": 1}


async def test_a_quota_notice_decided_before_the_run_is_shown_first() -> None:
    context = ctx("routine", notice=PLANNING_QUOTA_NOTICE)
    text, custom = await run(models([AIMessage("light plan")]), context)
    assert text.startswith(PLANNING_QUOTA_NOTICE)
    assert custom == [{"notice": PLANNING_QUOTA_NOTICE}]


async def test_a_rate_limited_routine_model_uses_the_fallback() -> None:
    context = ctx()
    text, _ = await run(models([rate_limited()], fallback=[AIMessage("from fallback")]), context)
    assert text == "from fallback"
    assert context.usage.model_calls == {"fallback-m": 1}


async def test_without_a_fallback_the_rate_limit_error_propagates() -> None:
    with pytest.raises(ModelRateLimitError):
        await run(models([rate_limited()]), ctx())


async def test_other_errors_are_not_retried_on_another_model() -> None:
    with pytest.raises(RuntimeError):
        await run(models([RuntimeError("boom")], fallback=[AIMessage("unused")]), ctx())
