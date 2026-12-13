"""Planning tools: rank and order tasks in code, so the model only has to pick the tool.

Pure functions over `TaskOut` lists (no database), exposed to the agent through the tasks
MCP server. The scores are simple and visible in each result's one-line reason.
"""

import heapq
from collections import Counter
from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel, Field

from app.features.tasks.schemas import Priority, Status, TaskOut

OVERDUE_BASE = 100
OVERDUE_PER_DAY = 5
DUE_TODAY = 80
DUE_SOON_BASE = 60  # due in 1..DUE_SOON_DAYS days: 60 - 5 per day
DUE_SOON_PER_DAY = 5
DUE_SOON_DAYS = 7
PRIORITY_POINTS: dict[str, int] = {"high": 20, "medium": 10, "low": 0}
PRIORITY_RANK: dict[str, int] = {"high": 0, "medium": 1, "low": 2}
UNBLOCKS_PER_TASK = 15
IN_PROGRESS = 12


class RankedTask(BaseModel):
    id: int
    title: str
    project: str | None
    status: Status
    priority: Priority
    due_date: date | None
    score: int
    reason: str = Field(description="Why it ranks here, in one line")


class OrderedTask(BaseModel):
    id: int
    title: str
    project: str | None
    status: Status
    priority: Priority
    due_date: date | None
    step: int = Field(description="1 = can start now; n = after the tasks of step n-1")
    waits_on: list[int] = Field(description="Open tasks in this list it waits on")


class DependencyOrder(BaseModel):
    order: list[OrderedTask]
    cycle: list[int] = Field(
        description="Tasks that can't be ordered: in a dependency cycle or waiting on one"
    )


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _due_part(due: date | None, today: date) -> tuple[int, str | None]:
    if due is None:
        return 0, None
    days = (due - today).days
    if days < 0:
        return OVERDUE_BASE + OVERDUE_PER_DAY * -days, f"{_plural(-days, 'day')} overdue"
    if days == 0:
        return DUE_TODAY, "due today"
    points = DUE_SOON_BASE - DUE_SOON_PER_DAY * days if days <= DUE_SOON_DAYS else 0
    return points, "due tomorrow" if days == 1 else f"due in {days} days"


def _order_key(task: TaskOut) -> tuple[bool, date, int, int]:
    """Due date first (no date last), then priority, then id."""
    return (
        task.due_date is None,
        task.due_date or date.max,
        PRIORITY_RANK[task.priority],
        task.id,
    )


def suggest_next_tasks(
    tasks: Sequence[TaskOut], *, today: date, limit: int = 5
) -> list[RankedTask]:
    """Open tasks that can start now, best first.

    Score = overdue days or closeness of the due date + priority + tasks it unblocks
    + already in progress. Tasks marked blocked or waiting on open tasks are left out.
    """
    open_tasks = [t for t in tasks if t.status != "done"]
    dependents = Counter(dep for t in open_tasks for dep in t.depends_on)
    ranked: list[tuple[int, TaskOut, str]] = []
    for t in open_tasks:
        if t.status == "blocked" or t.blocked_by:
            continue
        score, due_text = _due_part(t.due_date, today)
        parts = [due_text] if due_text else []
        if t.status == "in_progress":
            score += IN_PROGRESS
            parts.append("in progress")
        score += PRIORITY_POINTS[t.priority]
        parts.append(f"{t.priority} priority")
        if unblocks := dependents[t.id]:
            score += UNBLOCKS_PER_TASK * unblocks
            parts.append(f"unblocks {_plural(unblocks, 'task')}")
        ranked.append((score, t, " · ".join(parts)))
    ranked.sort(key=lambda item: (-item[0], *_order_key(item[1])))
    return [
        RankedTask(
            id=t.id,
            title=t.title,
            project=t.project,
            status=t.status,
            priority=t.priority,
            due_date=t.due_date,
            score=score,
            reason=reason,
        )
        for score, t, reason in ranked[: max(limit, 0)]
    ]


def dependency_order(tasks: Sequence[TaskOut], *, project: str | None = None) -> DependencyOrder:
    """Open tasks in an order that respects dependencies (Kahn's algorithm), grouped in steps.

    With `project`, only that project's tasks (any case) are ordered, and dependencies on
    tasks outside it are ignored. Tasks in a cycle, or waiting on one, are listed in `cycle`.
    """
    wanted = project.casefold() if project else None
    nodes = {
        t.id: t
        for t in tasks
        if t.status != "done" and (wanted is None or (t.project or "").casefold() == wanted)
    }
    waits_on = {i: sorted(d for d in set(t.depends_on) if d in nodes) for i, t in nodes.items()}
    dependents: dict[int, list[int]] = {i: [] for i in nodes}
    for i, deps in waits_on.items():
        for d in deps:
            dependents[d].append(i)

    remaining = {i: len(deps) for i, deps in waits_on.items()}
    ready = [(_order_key(nodes[i]), i) for i, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    step: dict[int, int] = {}
    while ready:
        _, i = heapq.heappop(ready)
        step[i] = 1 + max((step[d] for d in waits_on[i]), default=0)
        for dependent in dependents[i]:
            remaining[dependent] -= 1
            if remaining[dependent] == 0:
                heapq.heappush(ready, (_order_key(nodes[dependent]), dependent))

    ordered = sorted(step, key=lambda i: (step[i], _order_key(nodes[i])))
    return DependencyOrder(
        order=[
            OrderedTask(
                id=i,
                title=nodes[i].title,
                project=nodes[i].project,
                status=nodes[i].status,
                priority=nodes[i].priority,
                due_date=nodes[i].due_date,
                step=step[i],
                waits_on=waits_on[i],
            )
            for i in ordered
        ],
        cycle=sorted(i for i in nodes if i not in step),
    )
