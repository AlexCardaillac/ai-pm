"""Managing conversations: rename, delete, and the generated title after the first run."""

import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from langchain_core.exceptions import ModelRateLimitError
from sqlalchemy import select, text

from app.core.events import Event
from app.core.fake_llm import tool_call
from app.db import get_sessionmaker
from app.features.chat import service
from app.features.chat.tests.conftest import (
    Script,
    get_runs_for,
    new_thread,
    say,
    send,
)
from app.features.chat.titles import TitleResult, use_titler

MISSING = "00000000-0000-0000-0000-000000000000"


async def events_of(event_type: str) -> list[Event]:
    async with get_sessionmaker()() as session, session.begin():
        rows = await session.scalars(
            select(Event).where(Event.type == event_type).order_by(Event.id)
        )
        return list(rows)


async def checkpoint_rows(thread_id: str) -> int:
    async with get_sessionmaker()() as session, session.begin():
        total = 0
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            count = await session.scalar(
                text(f"SELECT count(*) FROM {table} WHERE thread_id = :id"), {"id": thread_id}
            )
            total += int(count or 0)
        return total


async def thread_of(client: httpx.AsyncClient, thread_id: str) -> dict[str, Any]:
    response = await client.get(f"/api/chat/threads/{thread_id}/messages")
    assert response.status_code == 200, response.text
    return response.json()["thread"]


class FakeTitler:
    """Answers with a fixed title (or none) and remembers what it was asked."""

    def __init__(self, title: str | None = "Sonar paper tasks") -> None:
        self.title = title
        self.asked: list[str] = []
        self.gate: asyncio.Event | None = None

    async def __call__(self, request: str) -> TitleResult:
        self.asked.append(request)
        if self.gate is not None:
            await self.gate.wait()
        return TitleResult(
            title=self.title,
            model="routine-m" if self.title else None,
            model_calls={"routine-m": 1},
            input_tokens=7,
            output_tokens=3,
        )


@pytest.fixture
def titler() -> Iterator[FakeTitler]:
    fake = FakeTitler()
    with use_titler(fake):
        yield fake


# --- rename ----------------------------------------------------------------------------------


async def test_a_thread_is_renamed(chat: httpx.AsyncClient) -> None:
    thread_id = await new_thread(chat)
    response = await chat.patch(
        f"/api/chat/threads/{thread_id}", json={"title": "  Sonar\n paper  plan "}
    )
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Sonar paper plan"
    listed = (await chat.get("/api/chat/threads")).json()
    assert [t["title"] for t in listed] == ["Sonar paper plan"]


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
async def test_a_rename_needs_a_title(chat: httpx.AsyncClient, title: str) -> None:
    thread_id = await new_thread(chat)
    response = await chat.patch(f"/api/chat/threads/{thread_id}", json={"title": title})
    assert response.status_code == 422
    assert (await thread_of(chat, thread_id))["title"] == "New chat"


async def test_renaming_an_unknown_thread_is_404(chat: httpx.AsyncClient) -> None:
    response = await chat.patch(f"/api/chat/threads/{MISSING}", json={"title": "Hi"})
    assert response.status_code == 404


async def test_a_renamed_thread_keeps_its_title_after_messages(
    app: FastAPI, chat: httpx.AsyncClient, script: Script, titler: FakeTitler
) -> None:
    thread_id = await new_thread(chat)
    await chat.patch(f"/api/chat/threads/{thread_id}", json={"title": "Mine"})
    script.routine.append(say("Hello."))
    await send(chat, thread_id, "Add three tasks for the sonar paper")
    await get_runs_for(app).wait_idle()
    assert (await thread_of(chat, thread_id))["title"] == "Mine"
    assert titler.asked == []


# --- delete ----------------------------------------------------------------------------------


async def test_deleting_a_thread_removes_its_history_and_approval(
    app: FastAPI, chat: httpx.AsyncClient, script: Script
) -> None:
    added = (await chat.post("/api/tasks", json={"title": "Old draft"})).json()
    thread_id = await new_thread(chat)
    script.routine.append(tool_call("delete_task", task_id=added["id"]))
    status, _ = await send(chat, thread_id, "Delete the old draft")
    assert status == 200
    assert len((await chat.get("/api/approvals")).json()) == 1
    assert await checkpoint_rows(thread_id) > 0
    usage_before = (await chat.get("/api/chat/usage")).json()

    response = await chat.delete(f"/api/chat/threads/{thread_id}")
    assert response.status_code == 204

    assert (await chat.get("/api/chat/threads")).json() == []
    assert (await chat.get("/api/approvals")).json() == []
    assert await checkpoint_rows(thread_id) == 0
    assert await app.state.agent.history(thread_id) == []
    assert (await chat.get(f"/api/chat/threads/{thread_id}/messages")).status_code == 404
    # Usage is kept: today's requests still count against the quotas.
    assert (await chat.get("/api/chat/usage")).json() == usage_before
    # The task the run was about is the owner's, untouched.
    assert (await chat.get(f"/api/tasks/{added['id']}")).status_code == 200
    [deleted] = await events_of("chat.thread_deleted")
    assert deleted.entity_id == thread_id
    assert deleted.payload == {"thread_id": thread_id}


async def test_deleting_one_thread_leaves_the_others(
    chat: httpx.AsyncClient, script: Script
) -> None:
    keep = await new_thread(chat)
    script.routine.extend([say("One."), say("Two.")])
    await send(chat, keep, "First chat")
    gone = await new_thread(chat)
    await send(chat, gone, "Second chat")
    assert (await chat.delete(f"/api/chat/threads/{gone}")).status_code == 204
    assert [t["id"] for t in (await chat.get("/api/chat/threads")).json()] == [keep]
    assert await checkpoint_rows(keep) > 0


async def test_deleting_an_unknown_thread_is_404(chat: httpx.AsyncClient) -> None:
    assert (await chat.delete(f"/api/chat/threads/{MISSING}")).status_code == 404
    thread_id = await new_thread(chat)
    assert (await chat.delete(f"/api/chat/threads/{thread_id}")).status_code == 204
    assert (await chat.delete(f"/api/chat/threads/{thread_id}")).status_code == 404


async def test_a_running_thread_cant_be_deleted(app: FastAPI, chat: httpx.AsyncClient) -> None:
    thread_id = await new_thread(chat)
    runs = get_runs_for(app)
    runs.reserve(UUID(thread_id))
    try:
        response = await chat.delete(f"/api/chat/threads/{thread_id}")
    finally:
        runs.release(UUID(thread_id))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert (await chat.get("/api/chat/threads")).json()[0]["id"] == thread_id


# --- generated titles ------------------------------------------------------------------------


async def test_the_first_run_gives_the_thread_a_generated_title(
    app: FastAPI, chat: httpx.AsyncClient, script: Script, titler: FakeTitler
) -> None:
    thread_id = await new_thread(chat)
    titler.gate = asyncio.Event()
    script.routine.append(say("Added."))
    status, events = await send(chat, thread_id, "Add three tasks for the sonar paper")
    assert status == 200
    assert events[-1] == ("done", {})
    # The reply is not held back: the trimmed message is the title until the model answers.
    thread = await thread_of(chat, thread_id)
    assert (thread["title"], thread["titling"]) == ("Add three tasks for the sonar paper", True)

    titler.gate.set()
    await get_runs_for(app).wait_idle()
    thread = await thread_of(chat, thread_id)
    assert (thread["title"], thread["titling"]) == ("Sonar paper tasks", False)
    assert titler.asked == ["Add three tasks for the sonar paper"]

    # Later messages don't retitle it.
    script.routine.append(say("Sure."))
    await send(chat, thread_id, "Something else entirely")
    await get_runs_for(app).wait_idle()
    assert (await thread_of(chat, thread_id))["title"] == "Sonar paper tasks"
    assert len(titler.asked) == 1

    # The title request shows in today's usage, but isn't a run.
    usage = (await chat.get("/api/chat/usage")).json()
    assert usage["runs"] == 2
    assert usage["model_calls"] == {"routine-m": 3}
    assert (usage["input_tokens"], usage["output_tokens"]) == (27, 13)
    [generated] = await events_of("chat.title_generated")
    assert generated.payload["model_calls"] == {"routine-m": 1}


async def test_without_a_title_from_the_model_the_trimmed_message_stays(
    app: FastAPI, chat: httpx.AsyncClient, script: Script
) -> None:
    fake = FakeTitler(title=None)
    thread_id = await new_thread(chat)
    script.routine.append(say("Hello."))
    with use_titler(fake):
        await send(chat, thread_id, "Add three tasks for the sonar paper")
        await get_runs_for(app).wait_idle()
    assert (await thread_of(chat, thread_id))["title"] == "Add three tasks for the sonar paper"
    assert len(fake.asked) == 1


async def test_a_failed_first_run_is_titled_after_the_next_good_one(
    app: FastAPI, chat: httpx.AsyncClient, script: Script, titler: FakeTitler
) -> None:
    thread_id = await new_thread(chat)
    script.routine.append(ModelRateLimitError("429"))
    await send(chat, thread_id, "Add three tasks for the sonar paper")
    await get_runs_for(app).wait_idle()
    assert titler.asked == []  # the run failed: no second request

    script.routine.append(say("Added."))
    await send(chat, thread_id, "Try again please")
    await get_runs_for(app).wait_idle()
    assert titler.asked == ["Add three tasks for the sonar paper"]  # from the first message
    assert (await thread_of(chat, thread_id))["title"] == "Sonar paper tasks"


async def test_a_paused_first_run_is_titled_too(
    app: FastAPI, chat: httpx.AsyncClient, script: Script, titler: FakeTitler
) -> None:
    added = (await chat.post("/api/tasks", json={"title": "Old draft"})).json()
    thread_id = await new_thread(chat)
    script.routine.append(tool_call("delete_task", task_id=added["id"]))
    await send(chat, thread_id, "Delete the old draft")
    await get_runs_for(app).wait_idle()
    assert (await thread_of(chat, thread_id))["title"] == "Sonar paper tasks"
    [approval] = (await chat.get("/api/approvals")).json()
    assert approval["thread_title"] == "Sonar paper tasks"


async def test_a_rename_during_titling_wins(
    app: FastAPI, chat: httpx.AsyncClient, script: Script, titler: FakeTitler
) -> None:
    thread_id = await new_thread(chat)
    titler.gate = asyncio.Event()
    script.routine.append(say("Added."))
    await send(chat, thread_id, "Add three tasks for the sonar paper")
    await chat.patch(f"/api/chat/threads/{thread_id}", json={"title": "Paper"})
    titler.gate.set()
    await get_runs_for(app).wait_idle()
    assert (await thread_of(chat, thread_id))["title"] == "Paper"


async def test_deleting_during_titling_drops_the_late_title(
    app: FastAPI, chat: httpx.AsyncClient, script: Script, titler: FakeTitler
) -> None:
    thread_id = await new_thread(chat)
    titler.gate = asyncio.Event()
    script.routine.append(say("Added."))
    await send(chat, thread_id, "Add three tasks for the sonar paper")
    assert (await chat.delete(f"/api/chat/threads/{thread_id}")).status_code == 204
    titler.gate.set()
    await get_runs_for(app).wait_idle()
    assert (await chat.get("/api/chat/threads")).json() == []


async def _let_title_land(app: FastAPI, titler: FakeTitler, thread_id: str) -> None:
    """Lets the gated title through and waits until it is saved and titling has ended."""
    assert titler.gate is not None
    titler.gate.set()
    await get_runs_for(app).wait_idle()
    assert not get_runs_for(app).is_titling(UUID(thread_id))


@pytest.mark.parametrize("endpoint", ["messages", "list"])
async def test_a_title_saved_while_reading_still_says_titling(
    app: FastAPI,
    chat: httpx.AsyncClient,
    script: Script,
    titler: FakeTitler,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    # The flags are taken before the row is read: a title saved in between is either in the
    # row, or the answer still says titling (and the app asks again). Never an old title with
    # titling false, which would leave the screen on the old title for good.
    thread_id = await new_thread(chat)
    titler.gate = asyncio.Event()
    script.routine.append(say("Added."))
    await send(chat, thread_id, "Add three tasks for the sonar paper")
    name = "get_thread" if endpoint == "messages" else "list_threads"
    read = getattr(service, name)

    async def read_then_title(*args: Any) -> Any:
        rows = await read(*args)
        await _let_title_land(app, titler, thread_id)
        return rows

    monkeypatch.setattr(service, name, read_then_title)
    if endpoint == "messages":
        thread = await thread_of(chat, thread_id)
    else:
        threads = (await chat.get("/api/chat/threads")).json()
        thread = next(t for t in threads if t["id"] == thread_id)
    assert (thread["title"], thread["titling"]) == ("Add three tasks for the sonar paper", True)

    monkeypatch.setattr(service, name, read)
    thread = await thread_of(chat, thread_id)
    assert (thread["title"], thread["titling"]) == ("Sonar paper tasks", False)


async def test_a_generated_title_never_replaces_an_owner_title() -> None:
    async with get_sessionmaker()() as session:
        thread = await service.create_thread(session)
        await service.note_message(session, thread.id, "First message")
        await service.rename_thread(session, thread.id, "Owner's title")
        await service.record_title(
            session,
            thread.id,
            TitleResult(title="Generated", model="m", model_calls={"m": 1}),
        )
        assert (await service.get_thread(session, thread.id)).title == "Owner's title"
