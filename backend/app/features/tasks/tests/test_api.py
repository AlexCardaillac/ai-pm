"""API tests for each tasks route (docs/PLAN.md, API contract)."""

from collections.abc import Iterator
from datetime import date
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from app.features.tasks.api import owner_date

TODAY = date(2026, 12, 3)


@pytest.fixture(autouse=True)
def fixed_today(app: FastAPI) -> Iterator[None]:
    app.dependency_overrides[owner_date] = lambda: TODAY
    yield
    app.dependency_overrides.clear()


async def _create(client: httpx.AsyncClient, **body: Any) -> dict[str, Any]:
    response = await client.post("/api/tasks", json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def test_quick_add_returns_201_then_200_for_the_same_client_id(
    auth_client: httpx.AsyncClient,
) -> None:
    body = {"client_id": str(uuid4()), "text": "Reply to reviewers #banq !h fri"}

    first = await auth_client.post("/api/tasks/quick", json=body)
    replay = await auth_client.post("/api/tasks/quick", json=body)

    assert (first.status_code, replay.status_code) == (201, 200)
    assert first.json() == replay.json()
    task = first.json()
    assert (task["title"], task["project"], task["priority"], task["due_date"]) == (
        "Reply to reviewers",
        "banq",
        "high",
        "2026-12-04",
    )
    assert len((await auth_client.get("/api/tasks")).json()) == 1


async def test_quick_add_with_no_title_is_422(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/api/tasks/quick", json={"client_id": str(uuid4()), "text": "!h fri"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_title"


async def test_create_with_client_id_twice_creates_one_task(
    auth_client: httpx.AsyncClient,
) -> None:
    body = {"title": "Draft SAS section", "client_id": str(uuid4())}

    first = await auth_client.post("/api/tasks", json=body)
    second = await auth_client.post("/api/tasks", json=body)

    assert (first.status_code, second.status_code) == (201, 200)
    assert len((await auth_client.get("/api/tasks")).json()) == 1


async def test_crud(auth_client: httpx.AsyncClient) -> None:
    task = await _create(auth_client, title="Rerun fits", project="sonar", due_date="2026-12-08")

    fetched = await auth_client.get(f"/api/tasks/{task['id']}")
    patched = await auth_client.patch(
        f"/api/tasks/{task['id']}", json={"status": "done", "notes": "K-distribution"}
    )
    deleted = await auth_client.delete(f"/api/tasks/{task['id']}")
    missing = await auth_client.get(f"/api/tasks/{task['id']}")

    assert fetched.json()["project"] == "sonar"
    assert patched.json()["status"] == "done"
    assert patched.json()["completed_at"] is not None
    assert deleted.status_code == 204
    assert missing.status_code == 404
    assert missing.json() == {
        "error": {"code": "not_found", "message": f"No task with id {task['id']}"}
    }


async def test_patch_rejects_null_title(auth_client: httpx.AsyncClient) -> None:
    task = await _create(auth_client, title="Keep my title")

    response = await auth_client.patch(f"/api/tasks/{task['id']}", json={"title": None})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_invalid_body_uses_the_error_shape(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post("/api/tasks", json={"title": "x", "priority": "urgent"})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "priority" in error["message"]


async def test_list_filters_by_query_parameters(auth_client: httpx.AsyncClient) -> None:
    await _create(auth_client, title="Reply to reviewers", project="banq", due_date="2026-12-01")
    await _create(auth_client, title="Water plants")

    async def titles(params: dict[str, str]) -> list[str]:
        response = await auth_client.get("/api/tasks", params=params)
        assert response.status_code == 200
        return [t["title"] for t in response.json()]

    assert await titles({"project": "banq"}) == ["Reply to reviewers"]
    assert await titles({"due_before": "2026-12-02"}) == ["Reply to reviewers"]
    assert await titles({"q": "water"}) == ["Water plants"]
    assert await titles({"status": "done"}) == []


async def test_dependency_cycle_is_rejected_with_422(auth_client: httpx.AsyncClient) -> None:
    a = await _create(auth_client, title="A")
    b = await _create(auth_client, title="B")
    added = await auth_client.post(
        f"/api/tasks/{a['id']}/dependencies", json={"depends_on_id": b["id"]}
    )

    cycle = await auth_client.post(
        f"/api/tasks/{b['id']}/dependencies", json={"depends_on_id": a["id"]}
    )
    self_dep = await auth_client.post(
        f"/api/tasks/{a['id']}/dependencies", json={"depends_on_id": a["id"]}
    )

    assert added.status_code == 200
    assert added.json()["blocked_by"] == [b["id"]]
    assert (cycle.status_code, cycle.json()["error"]["code"]) == (422, "dependency_cycle")
    assert (self_dep.status_code, self_dep.json()["error"]["code"]) == (422, "self_dependency")


async def test_remove_dependency(auth_client: httpx.AsyncClient) -> None:
    a = await _create(auth_client, title="A")
    b = await _create(auth_client, title="B")
    await auth_client.post(f"/api/tasks/{a['id']}/dependencies", json={"depends_on_id": b["id"]})

    removed = await auth_client.delete(f"/api/tasks/{a['id']}/dependencies/{b['id']}")
    again = await auth_client.delete(f"/api/tasks/{a['id']}/dependencies/{b['id']}")

    assert removed.json()["depends_on"] == []
    assert again.status_code == 404


async def test_today_view(auth_client: httpx.AsyncClient) -> None:
    await _create(auth_client, title="Late", due_date="2026-12-02")
    await _create(auth_client, title="Now", due_date="2026-12-03")
    await _create(auth_client, title="Someday")

    view = (await auth_client.get("/api/views/today")).json()

    assert view["date"] == "2026-12-03"
    assert [t["title"] for t in view["overdue"]] == ["Late"]
    assert [t["title"] for t in view["due_today"]] == ["Now"]
    assert [t["title"] for t in view["up_next"]] == ["Someday"]
    assert view["blocked"] == view["in_progress"] == []


async def test_projects(auth_client: httpx.AsyncClient) -> None:
    created = await auth_client.post("/api/projects", json={"name": "banq"})
    duplicate = await auth_client.post("/api/projects", json={"name": "BANQ"})
    await _create(auth_client, title="Late", project="banq", due_date="2026-12-01")
    renamed = await auth_client.patch(
        f"/api/projects/{created.json()['id']}", json={"name": "BANQ paper"}
    )
    listed = (await auth_client.get("/api/projects")).json()

    assert created.status_code == 201
    assert (duplicate.status_code, duplicate.json()["error"]["code"]) == (409, "project_exists")
    assert renamed.json()["name"] == "BANQ paper"
    assert [(p["name"], p["open_count"], p["overdue_count"]) for p in listed] == [
        ("BANQ paper", 1, 1)
    ]


async def test_quick_add_with_typed_at(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/api/tasks/quick",
        json={
            "client_id": str(uuid4()),
            "text": "Call Sam tmr",
            "typed_at": "2026-12-02T23:50:00+11:00",
        },
    )

    assert response.status_code == 201
    assert response.json()["due_date"] == "2026-12-03"


async def test_quick_add_rejects_a_naive_typed_at(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.post(
        "/api/tasks/quick",
        json={"client_id": str(uuid4()), "text": "Call Sam", "typed_at": "2026-12-02T23:50:00"},
    )

    assert response.status_code == 422


async def test_task_history(auth_client: httpx.AsyncClient) -> None:
    task = await _create(auth_client, title="Tracked")
    await auth_client.patch(f"/api/tasks/{task['id']}", json={"status": "done"})

    history = await auth_client.get(f"/api/tasks/{task['id']}/history")
    missing = await auth_client.get("/api/tasks/999/history")

    assert [e["type"] for e in history.json()] == ["task.completed", "task.updated", "task.created"]
    assert missing.status_code == 404
