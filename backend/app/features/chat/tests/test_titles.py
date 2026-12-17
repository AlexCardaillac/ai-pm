"""Generated chat titles: cleaning the model's answer and the model chain (no real model)."""

import time
from typing import Any

import pytest
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage, SystemMessage

from app.core.fake_llm import KeywordFakeModel, ScriptedChatModel, ScriptStep, tool_call
from app.core.llm import ModelSet, NamedModel
from app.features.chat import titles
from app.features.chat.titles import clean_title, write_title


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Sonar paper tasks", "Sonar paper tasks"),
        ('"Sonar paper tasks."', "Sonar paper tasks"),
        ("**Weekly plan**\n\nHere is why...", "Weekly plan"),
        ("Title: Reviewer replies", "Reviewer replies"),
        ("  « Plan de la semaine »  ", "Plan de la semaine"),
        ("`Inbox triage`!", "Inbox triage"),
        ("", None),
        ("   \n  ", None),
        ('""', None),
        (
            "Plan the sonar paper revisions and the figures and the reviewer replies this week",
            "Plan the sonar paper revisions and the figures and the",
        ),
    ],
)
def test_clean_title(answer: str, expected: str | None) -> None:
    assert clean_title(answer) == expected


def model_set(routine: list[ScriptStep], fallback: list[ScriptStep] | None = None) -> ModelSet:
    return ModelSet(
        routine=NamedModel("routine-m", ScriptedChatModel(steps=routine)),
        planning=NamedModel("planning-m", ScriptedChatModel(steps=[])),
        fallback=None
        if fallback is None
        else NamedModel("fallback-m", ScriptedChatModel(steps=fallback)),
    )


def seen(models: ModelSet, role: str) -> list[Any]:
    named = getattr(models, role)
    return named.model.seen


async def test_the_routine_model_writes_the_title() -> None:
    models = model_set([AIMessage(content='"Sonar paper tasks."')])
    result = await write_title(models, "Add three tasks for the sonar paper " + "x" * 2000)
    assert result.title == "Sonar paper tasks"
    assert result.model == "routine-m"
    assert result.model_calls == {"routine-m": 1}
    assert (result.input_tokens, result.output_tokens) == (10, 5)
    [messages] = seen(models, "routine")
    assert isinstance(messages[0], SystemMessage)
    assert messages[0].text.startswith(titles.PROMPT_START)
    assert len(messages[1].text) == titles.MAX_INPUT_CHARS
    assert seen(models, "planning") == []  # never the planning model: its quota is small


async def test_a_rate_limited_routine_model_falls_back() -> None:
    models = model_set([ModelRateLimitError("429")], [AIMessage(content="Reviewer replies")])
    result = await write_title(models, "Reply to the reviewers")
    assert (result.title, result.model) == ("Reviewer replies", "fallback-m")
    assert result.model_calls == {"fallback-m": 1}


async def test_without_a_working_model_there_is_no_title() -> None:
    result = await write_title(model_set([ModelRateLimitError("429")]), "Hello")
    assert result.title is None
    assert result.model_calls == {}


@pytest.mark.parametrize("answer", [AIMessage(content="  "), tool_call("list_tasks")])
async def test_an_unusable_answer_counts_but_gives_no_title(answer: AIMessage) -> None:
    result = await write_title(model_set([answer]), "Hello")
    assert result.title is None
    assert result.model_calls == {"routine-m": 1}


async def test_a_slow_model_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(titles, "TIMEOUT_SECONDS", 0.2)

    def slow(_: Any) -> AIMessage:
        time.sleep(1.0)
        return AIMessage(content="Too late")

    started = time.monotonic()
    result = await write_title(model_set([slow], [AIMessage(content="Not tried")]), "Hello")
    assert result.title is None
    assert time.monotonic() - started < 0.9


async def test_the_e2e_fake_model_answers_title_requests() -> None:
    fake = NamedModel("fake-routine", KeywordFakeModel())
    result = await write_title(ModelSet(fake, fake), "add Chat task 1234 for the paper")
    assert result.title == "About add Chat task 1234"
