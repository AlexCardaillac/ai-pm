"""Converting LangGraph output to SSE events and chat history."""

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from app.features.chat.service import title_from
from app.features.chat.stream import StreamTranslator, chat_messages, summarize_tool_result


def tool_message(text: str, *, status: str = "success") -> ToolMessage:
    return ToolMessage(content=text, tool_call_id="c1", name="x", status=status)  # type: ignore[arg-type]


def test_tool_summaries() -> None:
    assert summarize_tool_result(tool_message('{"result": [{"id": 1}, {"id": 2}]}')) == "2 results"
    assert summarize_tool_result(tool_message('{"result": [{"id": 1}]}')) == "1 result"
    assert summarize_tool_result(tool_message('{"id": 3, "title": "Figures"}')) == "Figures"
    assert (
        summarize_tool_result(tool_message('{"order": [{}, {}], "cycle": []}'))
        == "2 tasks in order"
    )
    assert summarize_tool_result(tool_message("No task with id 9\nmore", status="error")) == (
        "No task with id 9"
    )
    assert summarize_tool_result(tool_message("plain text")) == "plain text"


def test_only_the_model_nodes_text_becomes_tokens() -> None:
    translator = StreamTranslator()
    model = {"langgraph_node": "model"}
    summary = {"langgraph_node": "SummarizationMiddleware.before_model"}
    parts = [
        {"type": "messages", "data": (AIMessageChunk(content="Hel"), model)},
        {"type": "messages", "data": (AIMessageChunk(content="secret summary"), summary)},
        {"type": "messages", "data": (tool_message("[]"), {"langgraph_node": "tools"})},
        {"type": "custom", "data": {"notice": "Heads up."}},
        {"type": "updates", "data": {"model": {}}},
    ]
    events = [e for part in parts for e in translator.translate(part)]
    assert [(e.event, e.data.model_dump()) for e in events] == [
        ("token", {"text": "Hel"}),
        ("token", {"text": "Heads up.\n\n"}),
    ]


def test_tool_events_carry_the_name_to_the_end_event() -> None:
    translator = StreamTranslator()
    start = {"event": "tool-started", "tool_call_id": "c1", "tool_name": "list_tasks", "input": {}}
    end = {"event": "tool-finished", "tool_call_id": "c1", "output": tool_message('{"result": []}')}
    failed = {"event": "tool-error", "tool_call_id": "c2", "error": "boom"}
    events = [
        e
        for data in (start, end, failed)
        for e in translator.translate({"type": "tools", "data": data})
    ]
    assert [e.data.model_dump() for e in events] == [
        {"call_id": "c1", "name": "list_tasks", "args": {}},
        {"call_id": "c1", "name": "list_tasks", "ok": True, "summary": "0 results"},
        {"call_id": "c2", "name": "", "ok": False, "summary": "boom"},
    ]
    assert translator.tools_used == ["list_tasks"]


def test_history_folds_tool_results_into_assistant_messages() -> None:
    messages = [
        HumanMessage(
            "Here is a summary of the conversation",
            additional_kwargs={"lc_source": "summarization"},
        ),
        HumanMessage("Delete it", id="h1"),
        AIMessage(
            "", id="a1", tool_calls=[{"name": "delete_task", "args": {"task_id": 3}, "id": "c1"}]
        ),
        ToolMessage(
            "User rejected the tool call", tool_call_id="c1", name="delete_task", status="error"
        ),
        AIMessage("Left it alone.", id="a2"),
        AIMessage("", id="a3", tool_calls=[{"name": "list_tasks", "args": {}, "id": "c9"}]),
    ]
    out = [m.model_dump() for m in chat_messages(messages)]
    assert out == [
        {"id": "h1", "role": "user", "text": "Delete it", "tools": []},
        {
            "id": "a1",
            "role": "assistant",
            "text": "",
            "tools": [
                {
                    "call_id": "c1",
                    "name": "delete_task",
                    "args": {"task_id": 3},
                    "ok": False,
                    "summary": "User rejected the tool call",
                }
            ],
        },
        {"id": "a2", "role": "assistant", "text": "Left it alone.", "tools": []},
        {
            "id": "a3",
            "role": "assistant",
            "text": "",
            "tools": [
                {"call_id": "c9", "name": "list_tasks", "args": {}, "ok": None, "summary": None}
            ],
        },
    ]


def test_thread_titles_come_from_the_first_message() -> None:
    assert title_from("  Add three\ntasks  ") == "Add three tasks"
    long = "Plan the sonar paper revisions, the figures, the reviewer replies and the submission"
    assert title_from(long) == "Plan the sonar paper revisions, the figures, the reviewer…"
    assert len(title_from(long)) <= 61
    assert title_from("   ") == "New chat"
