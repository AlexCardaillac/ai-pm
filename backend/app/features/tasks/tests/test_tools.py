"""The tasks MCP server, called through an in-process MCP client against real Postgres."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.tasks import tools
from app.features.tasks.tools import describe_action, mcp

TODAY = date(2026, 12, 4)


@pytest.fixture
async def call(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    monkeypatch.setattr(tools, "today", lambda: TODAY)
    async with Client(mcp) as client:

        async def run(name: str, **args: Any) -> Any:
            result = await client.call_tool(name, args)
            return result.structured_content.get("result", result.structured_content)  # type: ignore[union-attr]

        yield run


async def test_the_server_lists_the_tutorial_and_planning_tools() -> None:
    async with Client(mcp) as client:
        names = {tool.name for tool in await client.list_tools()}
    assert names == {
        "add_task",
        "list_tasks",
        "update_task",
        "delete_task",
        "add_dependency",
        "overdue_tasks",
        "blocked_tasks",
        "suggest_next_tasks",
        "dependency_order",
        "today_summary",
    }


async def test_add_then_find_by_query(call: Any) -> None:
    added = await call("add_task", title="Draft intro", project="sonar", due_date="2026-12-10")
    assert added["project"] == "sonar"
    assert added["due_date"] == "2026-12-10"
    found = await call("list_tasks", query="intro")
    assert [t["id"] for t in found] == [added["id"]]
    assert "client_id" not in found[0]  # compact shape for the model


async def test_update_changes_only_the_given_fields(call: Any) -> None:
    added = await call("add_task", title="Reply to reviewers", priority="high")
    done = await call("update_task", task_id=added["id"], status="done")
    assert (done["status"], done["priority"], done["title"]) == ("done", "high", added["title"])


async def test_service_errors_reach_the_model_as_tool_errors(call: Any) -> None:
    with pytest.raises(ToolError, match="No task with id 999"):
        await call("update_task", task_id=999, status="done")
    first = await call("add_task", title="A")
    with pytest.raises(ToolError, match="cannot depend on itself"):
        await call("add_dependency", task_id=first["id"], depends_on_id=first["id"])
    with pytest.raises(ToolError, match="Invalid arguments"):
        await call("add_task", title="")


async def test_overdue_and_blocked(call: Any) -> None:
    late = await call("add_task", title="Late", due_date=str(TODAY - timedelta(days=2)))
    await call("add_task", title="Late but done", due_date=str(TODAY - timedelta(days=1)))
    done = (await call("list_tasks", query="but done"))[0]
    await call("update_task", task_id=done["id"], status="done")
    waiting = await call("add_task", title="Waiting")
    await call("add_dependency", task_id=waiting["id"], depends_on_id=late["id"])

    assert [t["title"] for t in await call("overdue_tasks")] == ["Late"]
    blocked = await call("blocked_tasks")
    assert [(t["title"], t["blocked_by"]) for t in blocked] == [("Waiting", [late["id"]])]


async def test_planning_tools_on_an_empty_database(call: Any) -> None:
    assert await call("suggest_next_tasks") == []
    assert await call("dependency_order") == {"order": [], "cycle": []}
    summary = await call("today_summary")
    assert summary["date"] == TODAY.isoformat()
    assert all(summary[k] == [] for k in ("overdue", "due_today", "in_progress", "blocked"))


async def test_planning_tools_use_the_ranking(call: Any) -> None:
    figures = await call("add_task", title="Figures", due_date=str(TODAY))
    submit = await call("add_task", title="Submit", priority="high")
    await call("add_dependency", task_id=submit["id"], depends_on_id=figures["id"])

    suggested = await call("suggest_next_tasks", limit=5)
    assert [(t["title"], t["reason"]) for t in suggested] == [
        ("Figures", "due today · medium priority · unblocks 1 task")
    ]
    order = await call("dependency_order")
    assert [(t["title"], t["step"]) for t in order["order"]] == [("Figures", 1), ("Submit", 2)]
    summary = await call("today_summary")
    assert [t["title"] for t in summary["due_today"]] == ["Figures"]


async def test_delete_and_its_approval_description(call: Any) -> None:
    added = await call("add_task", title="Make figures")
    line = await describe_action("delete_task", {"task_id": added["id"]})
    assert line == f'Delete "Make figures" (task {added["id"]})'
    assert await describe_action("add_task", {"title": "x"}) is None
    deleted = await call("delete_task", task_id=added["id"])
    assert deleted["title"] == "Make figures"
    assert await call("list_tasks") == []


async def test_the_model_is_told_how_to_split_title_and_notes() -> None:
    async with Client(mcp) as client:
        listed = {tool.name: tool for tool in await client.list_tools()}
    add = listed["add_task"]
    assert "details in notes" in (add.description or "")
    fields = add.input_schema["properties"]
    assert "in a few words" in fields["title"]["description"]
    assert "context" in fields["notes"]["description"]
    assert "Empty when the title says it all" in fields["notes"]["description"]
    update = listed["update_task"].input_schema["properties"]
    assert "Replaces the whole notes text" in update["notes"]["description"]
    assert "Details go in notes" in update["title"]["description"]


def test_the_prompt_snippet_asks_for_short_titles() -> None:
    from app.features.tasks import PROMPT_SNIPPET

    assert "the title is a few words" in PROMPT_SNIPPET
    assert "goes in notes" in PROMPT_SNIPPET


async def test_notes_still_default_to_empty_and_are_stored(call: Any) -> None:
    bare = await call("add_task", title="Buy printer ink")
    assert bare["notes"] == ""
    detailed = await call(
        "add_task", title="Book the dentist", notes="Molar hurts since Sunday. Dr Lee, 9am slots."
    )
    assert detailed["notes"] == "Molar hurts since Sunday. Dr Lee, 9am slots."
    updated = await call(
        "update_task", task_id=detailed["id"], notes=detailed["notes"] + " Bring the X-rays."
    )
    assert updated["notes"].endswith("Bring the X-rays.")
    assert updated["title"] == "Book the dentist"
