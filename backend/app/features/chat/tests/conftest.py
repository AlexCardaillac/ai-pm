"""Chat test helpers: an app whose agent uses scripted models and in-process MCP servers."""

import json
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from app.config import get_settings
from app.core.agent import AgentRuntime
from app.core.fake_llm import ScriptedChatModel, ScriptStep, tool_call
from app.core.llm import ModelSet, NamedModel
from app.core.mcp import in_process_targets
from app.features.chat.api import get_runs
from app.features.chat.titles import TitleResult, use_titler


@dataclass
class Script:
    """The steps each model will take, filled in by a test before it sends a message."""

    routine: list[ScriptStep] = field(default_factory=list[ScriptStep])
    planning: list[ScriptStep] = field(default_factory=list[ScriptStep])

    def models(self) -> ModelSet:
        return ModelSet(
            routine=NamedModel("routine-m", ScriptedChatModel(steps=self.routine)),
            planning=NamedModel("planning-m", ScriptedChatModel(steps=self.planning)),
        )


def runtime_for(app: FastAPI, script: Script) -> AgentRuntime:
    """A runtime sharing the script's lists, so steps added later are still seen."""
    models = script.models()
    # ScriptedChatModel copies the list on validation; point it back at the script's lists.
    models.routine.model.steps = script.routine  # type: ignore[attr-defined]
    models.planning.model.steps = script.planning  # type: ignore[attr-defined]
    return AgentRuntime(
        app.state.features,
        get_settings(),
        models=models,
        targets=in_process_targets(app.state.features),
    )


async def no_title(_request: str) -> TitleResult:
    return TitleResult(title=None)


@pytest.fixture(autouse=True)
def _no_generated_titles() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    """Titles stay the trimmed first message unless a test sets a titler: the default one would
    take a step from the scripted routine model."""
    with use_titler(no_title):
        yield


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
async def chat(
    app: FastAPI, auth_client: httpx.AsyncClient, script: Script
) -> AsyncIterator[httpx.AsyncClient]:
    app.state.agent = runtime_for(app, script)
    yield auth_client
    await get_runs_for(app).wait_idle()


def get_runs_for(app: FastAPI) -> Any:
    class _Request:
        def __init__(self) -> None:
            self.app = app

    return get_runs(_Request())  # type: ignore[arg-type]


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    """`event:`/`data:` blocks -> [(event, data)]; keep-alive comments are skipped."""
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        name, data = None, None
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
        if name and data is not None:
            events.append((name, data))
    return events


async def send(
    client: httpx.AsyncClient, thread_id: str, text: str, *, plan: bool = False
) -> tuple[int, list[tuple[str, dict[str, Any]]]]:
    response = await client.post(
        f"/api/chat/threads/{thread_id}/messages", json={"text": text, "plan": plan}
    )
    return response.status_code, parse_sse(response.text) if response.status_code == 200 else []


async def resume(
    client: httpx.AsyncClient, thread_id: str, *decisions: dict[str, Any]
) -> httpx.Response:
    return await client.post(
        f"/api/chat/threads/{thread_id}/resume", json={"decisions": list(decisions)}
    )


async def new_thread(client: httpx.AsyncClient) -> str:
    response = await client.post("/api/chat/threads", json={})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def last_result(messages: list[BaseMessage]) -> Any:
    message = messages[-1]
    assert isinstance(message, ToolMessage), message
    data = json.loads(message.text)
    return data["result"] if isinstance(data, dict) and set(data) == {"result"} else data


def then_call(name: str, build: Callable[[Any], dict[str, Any]]) -> ScriptStep:
    """A step that calls `name` with arguments built from the previous tool's result."""
    return lambda messages: tool_call(name, **build(last_result(messages)))


def say(text: str) -> AIMessage:
    return AIMessage(content=text)


def names(events: list[tuple[str, dict[str, Any]]], kind: str) -> list[str]:
    return [data["name"] for event, data in events if event == kind]
