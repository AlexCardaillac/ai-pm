"""Turn LangGraph output into the chat API's shapes: SSE events while a run streams, and
chat messages when a thread's history is read back from the checkpoint."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from app.features.chat.schemas import (
    ChatEvent,
    ChatMessageOut,
    TokenData,
    TokenEvent,
    ToolCallOut,
    ToolEndData,
    ToolEndEvent,
    ToolStartData,
    ToolStartEvent,
    ToolTaskRef,
)

MODEL_NODE = "model"  # create_agent's model node; other nodes (summarization) stay silent
SUMMARY_LENGTH = 120


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _result_data(message: ToolMessage) -> Any:
    """A tool result's JSON, unwrapped from FastMCP's {"result": ...}; None if it isn't JSON."""
    try:
        data: Any = json.loads(message.text.strip())
    except ValueError:
        return None
    if isinstance(data, dict) and set(data) == {"result"}:  # pyright: ignore[reportUnknownArgumentType]
        return data["result"]
    return data


# The keys of the tasks feature's one-task result (tasks.tools.ToolTask). Chat doesn't import
# tasks: it recognises the shape, so the chip can show the project and open the task.
_TASK_KEYS = {"id", "title", "project", "status"}


def task_of(message: ToolMessage) -> ToolTaskRef | None:
    """The task in a successful one-task result, or None."""
    if message.status == "error":
        return None
    data = _result_data(message)
    if not isinstance(data, dict) or not _TASK_KEYS.issubset(data):  # pyright: ignore[reportUnknownArgumentType]
        return None
    task_id: object = data["id"]
    project: object = data["project"]
    if type(task_id) is not int or not (project is None or isinstance(project, str)):
        return None
    return ToolTaskRef(id=task_id, project=project)


def summarize_tool_result(message: ToolMessage) -> str:
    """A few words for the tool chip: '3 results', a task's title, or the error."""
    text = message.text.strip()
    if message.status == "error":
        return text.splitlines()[0][:SUMMARY_LENGTH] if text else "Failed"
    try:
        data: Any = json.loads(text)
    except ValueError:
        return text[:SUMMARY_LENGTH] or "Done"
    if isinstance(data, dict) and set(data) == {"result"}:  # pyright: ignore[reportUnknownArgumentType]
        data = data["result"]
    if isinstance(data, list):
        return _plural(len(data), "result")  # pyright: ignore[reportUnknownArgumentType]
    if isinstance(data, dict):
        if isinstance(title := data.get("title"), str):  # pyright: ignore[reportUnknownMemberType]
            return title[:SUMMARY_LENGTH]
        if isinstance(order := data.get("order"), list):  # pyright: ignore[reportUnknownMemberType]
            return _plural(len(order), "task") + " in order"  # pyright: ignore[reportUnknownArgumentType]
    return "Done"


class StreamTranslator:
    """Maps v2 stream parts (`messages`, `tools`, `custom`) to SSE events for one run."""

    def __init__(self) -> None:
        self.tool_names: dict[str, str] = {}
        self.tools_used: list[str] = []

    def translate(self, part: Mapping[str, object]) -> list[ChatEvent]:
        kind = part.get("type")
        data: Any = part.get("data")
        if kind == "messages":
            message, metadata = data
            if (
                isinstance(message, AIMessage)
                and metadata.get("langgraph_node") == MODEL_NODE
                and (text := message.text)
            ):
                return [TokenEvent(data=TokenData(text=text))]
        elif kind == "tools":
            return self._tool_event(data)
        elif kind == "custom" and isinstance(data, dict) and "notice" in data:
            return [TokenEvent(data=TokenData(text=f"{data['notice']}\n\n"))]
        return []

    def _tool_event(self, data: dict[str, Any]) -> list[ChatEvent]:
        call_id = str(data.get("tool_call_id", ""))
        event = data.get("event")
        if event == "tool-started":
            name = str(data.get("tool_name", ""))
            self.tool_names[call_id] = name
            self.tools_used.append(name)
            args = data.get("input")
            return [
                ToolStartEvent(
                    data=ToolStartData(
                        call_id=call_id, name=name, args=args if isinstance(args, dict) else {}
                    )
                )
            ]
        name = self.tool_names.get(call_id, "")
        if event == "tool-finished":
            output = data.get("output")
            if isinstance(output, ToolMessage):
                ok, summary = output.status != "error", summarize_tool_result(output)
                task = task_of(output)
            else:
                ok, summary, task = True, "Done", None
            return [
                ToolEndEvent(
                    data=ToolEndData(call_id=call_id, name=name, ok=ok, summary=summary, task=task)
                )
            ]
        if event == "tool-error":
            summary = str(data.get("error") or "Failed")[:SUMMARY_LENGTH]
            return [
                ToolEndEvent(
                    data=ToolEndData(call_id=call_id, name=name, ok=False, summary=summary)
                )
            ]
        return []


def chat_messages(messages: Sequence[BaseMessage]) -> list[ChatMessageOut]:
    """A thread's history for the UI: user and assistant messages, with each assistant
    message's tool calls and their outcomes. Summaries and tool messages are folded in."""
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    out: list[ChatMessageOut] = []
    for index, message in enumerate(messages):
        message_id = message.id or f"m{index}"
        if isinstance(message, HumanMessage):
            if message.additional_kwargs.get("lc_source") == "summarization":
                continue
            out.append(ChatMessageOut(id=message_id, role="user", text=message.text, tools=[]))
        elif isinstance(message, AIMessage):
            tools: list[ToolCallOut] = []
            for call in message.tool_calls:
                call_id = call.get("id") or ""
                result = results.get(call_id)
                tools.append(
                    ToolCallOut(
                        call_id=call_id,
                        name=call["name"],
                        args=dict(call["args"]),
                        ok=None if result is None else result.status != "error",
                        summary=None if result is None else summarize_tool_result(result),
                        task=None if result is None else task_of(result),
                    )
                )
            if message.text or tools:
                out.append(
                    ChatMessageOut(id=message_id, role="assistant", text=message.text, tools=tools)
                )
    return out
