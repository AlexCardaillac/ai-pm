"""Chat API: streaming runs, approvals, routing and usage, with scripted models."""

import time
from typing import Any

import httpx
from fastapi import FastAPI
from langchain_core.exceptions import ModelRateLimitError
from sqlalchemy import select

from app.core.events import Event
from app.core.fake_llm import tool_call
from app.core.routing import PLANNING_QUOTA_NOTICE
from app.db import get_sessionmaker
from app.features.chat import runs
from app.features.chat.tests.conftest import (
    Script,
    names,
    new_thread,
    resume,
    runtime_for,
    say,
    send,
    then_call,
)


async def events_of(event_type: str) -> list[Event]:
    async with get_sessionmaker()() as session, session.begin():
        rows = await session.scalars(
            select(Event).where(Event.type == event_type).order_by(Event.id)
        )
        return list(rows)


async def task_titles(client: httpx.AsyncClient) -> list[str]:
    return sorted(t["title"] for t in (await client.get("/api/tasks")).json())


def paper_tasks(script: Script) -> None:
    """Step 4, message 1: add three sonar-paper tasks and a dependency."""
    script.routine.extend(
        [
            tool_call("add_task", title="Draft the sonar paper", project="sonar"),
            tool_call("add_task", title="Make figures", project="sonar", priority="high"),
            tool_call("add_task", title="Reply to reviewers", project="sonar"),
            then_call("list_tasks", lambda _: {"project": "sonar"}),
            then_call(
                "add_dependency",
                lambda tasks: {
                    "task_id": next(t["id"] for t in tasks if t["title"].startswith("Draft")),
                    "depends_on_id": next(t["id"] for t in tasks if t["title"] == "Make figures"),
                },
            ),
            say("Added 3 tasks to sonar; the draft waits on the figures."),
        ]
    )


# --- threads ---------------------------------------------------------------------------------


async def test_threads_are_created_and_listed(chat: httpx.AsyncClient) -> None:
    thread_id = await new_thread(chat)
    listed = (await chat.get("/api/chat/threads")).json()
    assert [(t["id"], t["title"], t["running"]) for t in listed] == [(thread_id, "New chat", False)]
    history = (await chat.get(f"/api/chat/threads/{thread_id}/messages")).json()
    assert history["messages"] == []
    assert history["thread"]["pending_approval"] is None


async def test_unknown_threads_are_404(chat: httpx.AsyncClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    assert (await chat.get(f"/api/chat/threads/{missing}/messages")).status_code == 404
    status, _ = await send(chat, missing, "hello")
    assert status == 404
    # The failed request released the thread: nothing is left "running".
    assert (await resume(chat, missing, {"type": "approve"})).status_code == 404


async def test_chat_needs_the_session_cookie(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/chat/threads")).status_code == 401
    assert (await client.get("/api/approvals")).status_code == 401


# --- the tutorial's Step 4 conversation ------------------------------------------------------


async def test_tutorial_step_4_conversation(
    app: FastAPI, chat: httpx.AsyncClient, script: Script
) -> None:
    thread_id = await new_thread(chat)

    # 1. Add three tasks with a dependency.
    paper_tasks(script)
    status, events = await send(chat, thread_id, "Add three tasks for the sonar paper")
    assert status == 200
    assert names(events, "tool_start") == [
        "add_task", "add_task", "add_task", "list_tasks", "add_dependency"
    ]  # fmt: skip
    assert all(data["ok"] for event, data in events if event == "tool_end")
    assert events[-1] == ("done", {})
    assert ("token", {"text": "Added 3 tasks to sonar; the draft waits on the figures."}) in events
    assert await task_titles(chat) == [
        "Draft the sonar paper",
        "Make figures",
        "Reply to reviewers",
    ]

    # 2. What's blocked, and what first? The planning tools do the work.
    script.routine.extend(
        [
            tool_call("blocked_tasks"),
            tool_call("suggest_next_tasks"),
            say("The draft waits on the figures. Start with Make figures."),
        ]
    )
    status, events = await send(
        chat, thread_id, "What's blocked, and what should I do first today?"
    )
    assert status == 200
    assert names(events, "tool_start") == ["blocked_tasks", "suggest_next_tasks"]
    ends = {data["name"]: data["summary"] for event, data in events if event == "tool_end"}
    assert ends == {"blocked_tasks": "1 result", "suggest_next_tasks": "2 results"}

    # 3. Mark the reviewer replies done.
    script.routine.extend(
        [
            tool_call("list_tasks", query="reviewers"),
            then_call("update_task", lambda found: {"task_id": found[0]["id"], "status": "done"}),
            say("Marked 'Reply to reviewers' done."),
        ]
    )
    status, events = await send(chat, thread_id, "Mark the reviewer replies done.")
    assert status == 200
    assert names(events, "tool_start") == ["list_tasks", "update_task"]
    done = (await chat.get("/api/tasks", params={"status": "done"})).json()
    assert [t["title"] for t in done] == ["Reply to reviewers"]

    # 4. Delete the figures task: the run pauses for approval...
    script.routine.extend(
        [
            tool_call("list_tasks", query="figures"),
            then_call("delete_task", lambda found: {"task_id": found[0]["id"]}),
        ]
    )
    status, events = await send(chat, thread_id, "Delete the figures task.")
    assert status == 200
    approval = next(data for event, data in events if event == "approval_required")
    [action] = approval["actions"]
    assert action["name"] == "delete_task"
    assert action["description"] == f'Delete "Make figures" (task {action["args"]["task_id"]})'
    assert events[-1] == ("done", {})
    approvals = (await chat.get("/api/approvals")).json()
    assert [(a["thread_id"], a["actions"][0]["name"]) for a in approvals] == [
        (thread_id, "delete_task")
    ]

    # ...a new message is refused while it waits...
    status, _ = await send(chat, thread_id, "Something else")
    assert status == 409

    # ...and rejecting leaves the data unchanged, with the agent acknowledging it.
    script.routine.append(say("OK, I left the figures task alone."))
    response = await resume(chat, thread_id, {"type": "reject", "message": "Keep it"})
    assert response.status_code == 200
    assert "OK, I left the figures task alone." in response.text
    assert "Make figures" in await task_titles(chat)
    seen = app.state.agent.models.routine.model.seen[-1]  # what the model saw last
    assert any("rejected" in m.text and "Keep it" in m.text for m in seen)
    assert (await chat.get("/api/approvals")).json() == []

    # History reads back from the checkpoint, tool chips included.
    history = (await chat.get(f"/api/chat/threads/{thread_id}/messages")).json()
    user_texts = [m["text"] for m in history["messages"] if m["role"] == "user"]
    assert user_texts[0] == "Add three tasks for the sonar paper"
    delete_chip = next(
        tool for m in history["messages"] for tool in m["tools"] if tool["name"] == "delete_task"
    )
    assert delete_chip["ok"] is False
    assert history["thread"]["title"] == "Add three tasks for the sonar paper"

    # Events for the push notifier (M4) and the audit log.
    [requested] = await events_of("approval.requested")
    assert requested.payload["thread_id"] == thread_id
    [resolved] = await events_of("approval.resolved")
    assert resolved.payload["decisions"] == [{"name": "delete_task", "type": "reject"}]


# --- approvals -------------------------------------------------------------------------------


async def pause_on_delete(chat: httpx.AsyncClient, script: Script) -> tuple[str, int]:
    added = (await chat.post("/api/tasks", json={"title": "Old draft"})).json()
    thread_id = await new_thread(chat)
    script.routine.append(tool_call("delete_task", task_id=added["id"]))
    status, events = await send(chat, thread_id, "Delete the old draft")
    assert status == 200
    assert [e for e, _ in events][-2:] == ["approval_required", "done"]
    return thread_id, added["id"]


async def test_approving_runs_the_action(chat: httpx.AsyncClient, script: Script) -> None:
    thread_id, task_id = await pause_on_delete(chat, script)
    script.routine.append(say("Deleted."))
    response = await resume(chat, thread_id, {"type": "approve"})
    assert response.status_code == 200
    assert "tool_end" in response.text
    assert (await chat.get(f"/api/tasks/{task_id}")).status_code == 404


async def test_a_second_answer_to_the_same_approval_is_409(
    chat: httpx.AsyncClient, script: Script
) -> None:
    thread_id, _ = await pause_on_delete(chat, script)
    script.routine.append(say("Left it."))
    assert (await resume(chat, thread_id, {"type": "reject"})).status_code == 200
    second = await resume(chat, thread_id, {"type": "approve"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "no_pending_approval"


async def test_decisions_must_match_the_pending_actions(
    chat: httpx.AsyncClient, script: Script
) -> None:
    thread_id, _ = await pause_on_delete(chat, script)
    response = await resume(chat, thread_id, {"type": "approve"}, {"type": "approve"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_count"
    assert len((await chat.get("/api/approvals")).json()) == 1


async def test_an_approval_survives_a_restart(
    app: FastAPI, chat: httpx.AsyncClient, script: Script
) -> None:
    thread_id, task_id = await pause_on_delete(chat, script)
    # "Restart": drop the runtime (its connection pool and compiled graph) and build a new one,
    # as a new api process would. Only Postgres carries the paused run over.
    await app.state.agent.aclose()
    fresh = Script(routine=[say("Deleted it.")])
    app.state.agent = runtime_for(app, fresh)

    assert [a["thread_id"] for a in (await chat.get("/api/approvals")).json()] == [thread_id]
    response = await resume(chat, thread_id, {"type": "approve"})
    assert response.status_code == 200
    assert "Deleted it." in response.text
    assert (await chat.get(f"/api/tasks/{task_id}")).status_code == 404


# --- routing, usage and errors ---------------------------------------------------------------


async def test_planning_messages_use_the_planning_model(
    chat: httpx.AsyncClient, script: Script
) -> None:
    thread_id = await new_thread(chat)
    script.planning.append(say("Here's a plan."))
    status, events = await send(chat, thread_id, "Plan my week")
    assert status == 200
    assert ("token", {"text": "Here's a plan."}) in events
    script.planning.append(say("Chip plan."))
    status, events = await send(chat, thread_id, "What next?", plan=True)
    assert status == 200
    assert ("token", {"text": "Chip plan."}) in events
    script.routine.append(say("Routine answer."))
    await send(chat, thread_id, "What's on today?")

    completed = await events_of("agent.run_completed")
    assert [(e.payload["route"], e.payload["route_reason"]) for e in completed] == [
        ("planning", "keyword: plan"),
        ("planning", "plan chip"),
        ("routine", "default"),
    ]
    assert completed[0].payload["model_calls"] == {"planning-m": 1}
    usage = (await chat.get("/api/chat/usage")).json()
    assert usage["runs"] == 3
    assert usage["model_calls"] == {"planning-m": 2, "routine-m": 1}
    assert (usage["planning_model"], usage["planning_used"]) == ("planning-m", 2)
    assert usage["input_tokens"] == 30


async def test_a_used_up_planning_quota_answers_with_the_routine_model(
    chat: httpx.AsyncClient, script: Script, monkeypatch: Any
) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "planning_daily_quota", 0)
    thread_id = await new_thread(chat)
    script.routine.append(say("A lighter plan."))
    status, events = await send(chat, thread_id, "Plan my week")
    assert status == 200
    tokens = "".join(data["text"] for event, data in events if event == "token")
    assert tokens == f"{PLANNING_QUOTA_NOTICE}\n\nA lighter plan."
    history = (await chat.get(f"/api/chat/threads/{thread_id}/messages")).json()
    assert history["messages"][-1]["text"].startswith(PLANNING_QUOTA_NOTICE)


async def test_a_rate_limit_without_fallback_is_an_error_event(
    chat: httpx.AsyncClient, script: Script
) -> None:
    thread_id = await new_thread(chat)
    script.routine.append(ModelRateLimitError("429"))
    status, events = await send(chat, thread_id, "Hello")
    assert status == 200
    [(event, data)] = events
    assert event == "error"
    assert data["code"] == "rate_limited"
    assert "resets at" in data["message"]
    [completed] = await events_of("agent.run_completed")
    assert completed.payload["outcome"] == "rate_limited"


async def test_a_slow_run_times_out(
    chat: httpx.AsyncClient, script: Script, monkeypatch: Any
) -> None:
    monkeypatch.setattr(runs, "RUN_TIMEOUT_SECONDS", 0.3)

    def slow(_: Any) -> Any:
        time.sleep(1.0)
        return say("too late")

    thread_id = await new_thread(chat)
    script.routine.append(slow)
    status, events = await send(chat, thread_id, "Hello")
    assert status == 200
    assert [e for e, _ in events] == ["error"]
    assert events[0][1]["code"] == "timeout"


async def test_without_a_model_key_chat_says_so(
    app: FastAPI, auth_client: httpx.AsyncClient
) -> None:
    # The app's own runtime: settings have no GEMINI_API_KEY in tests.
    thread_id = await new_thread(auth_client)
    status, events = await send(auth_client, thread_id, "Hello")
    assert status == 200
    assert events == [
        (
            "error",
            {
                "code": "model_not_configured",
                "message": "GEMINI_API_KEY is not set in .env, so the assistant is off.",
            },
        )
    ]
    # History still works without a key.
    assert (await auth_client.get(f"/api/chat/threads/{thread_id}/messages")).status_code == 200
