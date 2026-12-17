"""Fake chat models: tests and e2e never call a real provider (CLAUDE.md rule 7).

- `ScriptedChatModel` replies from a script, for unit and API tests.
- `KeywordFakeModel` follows a few keyword rules, for the e2e stack (AGENT_FAKE_MODEL=1):
  "add <title>" (or "add <title> to project <name>"), "delete <words>" (asks for approval) and
  anything else ("what next").
  A chat-title request (chat.titles) gets "About <the request's first four words>".
"""

import json
from collections.abc import Callable, Sequence
from typing import Annotated, Any
from uuid import uuid4

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict, Field, SkipValidation

type ScriptStep = AIMessage | Exception | Callable[[list[BaseMessage]], AIMessage]

# chat.titles starts its prompt with this, so the e2e fake can tell title requests apart.
TITLE_PROMPT_START = "Write a title for a chat"


def tool_call(name: str, **args: Any) -> AIMessage:
    """An assistant message that calls one tool."""
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": f"call_{uuid4().hex[:8]}"}]
    )


class _ToolCallingFake(BaseChatModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> _ToolCallingFake:  # type: ignore[override]
        return self

    def _reply(self, messages: list[BaseMessage]) -> AIMessage:
        raise NotImplementedError

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        message = self._reply(messages)
        message.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
        return ChatResult(generations=[ChatGeneration(message=message)])


class ScriptedChatModel(_ToolCallingFake):
    """Returns the script's steps in order. A step can be a message, an exception to raise
    (e.g. a rate limit), or a function of the conversation so far."""

    steps: Annotated[list[ScriptStep], SkipValidation]
    seen: list[list[BaseMessage]] = Field(default_factory=list[list[BaseMessage]])

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    def _reply(self, messages: list[BaseMessage]) -> AIMessage:
        self.seen.append(list(messages))
        if not self.steps:
            raise AssertionError("ScriptedChatModel: the script has no more steps")
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        message = step(messages) if callable(step) else step
        return message.model_copy(deep=True)


def tool_result(message: ToolMessage) -> Any:
    """The JSON a tool returned, from the text of its ToolMessage."""
    text = message.text
    try:
        return json.loads(text)
    except ValueError:
        return text


class KeywordFakeModel(_ToolCallingFake):
    """A predictable stand-in for Gemini in the e2e stack."""

    @property
    def _llm_type(self) -> str:
        return "keyword-fake"

    def _reply(self, messages: list[BaseMessage]) -> AIMessage:
        human = next(m for m in reversed(messages) if isinstance(m, HumanMessage))
        request = human.text.strip()
        first = messages[0]
        if isinstance(first, SystemMessage) and first.text.startswith(TITLE_PROMPT_START):
            return AIMessage(content="About " + " ".join(request.split()[:4]))
        last = messages[-1]
        if isinstance(last, HumanMessage):
            lowered = request.lower()
            if lowered.startswith("add "):
                title, _, project = request[4:].partition(" to project ")
                if project.strip():
                    return tool_call("add_task", title=title.strip(), project=project.strip())
                return tool_call("add_task", title=title.strip())
            if lowered.startswith("delete "):
                return tool_call("list_tasks", query=request[7:].strip())
            return tool_call("suggest_next_tasks", limit=3)
        if not isinstance(last, ToolMessage):
            return AIMessage(content="Done.")
        result = tool_result(last)
        if last.status == "error":
            return AIMessage(content=f"OK, I didn't do that. ({last.text})")
        if last.name == "list_tasks" and request.lower().startswith("delete "):
            found = _items(result)
            if not found:
                return AIMessage(content="I couldn't find that task.")
            return tool_call("delete_task", task_id=found[0]["id"])
        if last.name == "delete_task":
            return AIMessage(content=f'Deleted "{result.get("title", "the task")}".')
        if last.name == "add_task":
            return AIMessage(content=f'Added "{result.get("title", "the task")}".')
        titles = [str(item.get("title")) for item in _items(result)]
        if not titles:
            return AIMessage(content="Nothing to suggest right now.")
        return AIMessage(content="Start with: " + "; ".join(titles) + ".")


def _items(result: Any) -> list[dict[str, Any]]:
    """Tool results that are lists arrive either bare or wrapped as {"result": [...]}."""
    if isinstance(result, dict) and "result" in result:
        result = result["result"]  # pyright: ignore[reportUnknownVariableType]
    if not isinstance(result, list):
        return []
    items: list[Any] = list(result)  # pyright: ignore[reportUnknownArgumentType]
    return [item for item in items if isinstance(item, dict)]
