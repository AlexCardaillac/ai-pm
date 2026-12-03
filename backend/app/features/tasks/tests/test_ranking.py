"""Planning tools: pure functions over task lists, so the small model doesn't do arithmetic."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from app.features.tasks.ranking import RankedTask, dependency_order, suggest_next_tasks
from app.features.tasks.schemas import Priority, Status, TaskOut

TODAY = date(2026, 12, 4)  # a Friday
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def task(
    task_id: int,
    *,
    title: str | None = None,
    status: Status = "todo",
    priority: Priority = "medium",
    due: int | None = None,
    depends_on: list[int] | None = None,
    blocked_by: list[int] | None = None,
    project: str | None = None,
) -> TaskOut:
    """A task due `due` days from TODAY (negative = overdue)."""
    deps = depends_on or []
    return TaskOut(
        id=task_id,
        client_id=uuid4(),
        title=title or f"Task {task_id}",
        notes="",
        project=project,
        project_id=None,
        status=status,
        priority=priority,
        due_date=None if due is None else TODAY + timedelta(days=due),
        remind_at=None,
        source="api",
        created_at=NOW,
        updated_at=NOW,
        completed_at=None,
        depends_on=deps,
        blocked_by=deps if blocked_by is None else blocked_by,
    )


# --- suggest_next_tasks ---------------------------------------------------------------------


def ids(results: Sequence[RankedTask]) -> list[int]:
    return [r.id for r in results]


def test_suggest_on_an_empty_list_returns_nothing() -> None:
    assert suggest_next_tasks([], today=TODAY) == []


def test_suggest_skips_done_blocked_and_waiting_tasks() -> None:
    tasks = [
        task(1, status="done"),
        task(2, status="blocked"),
        task(3, depends_on=[4]),  # waits on open task 4
        task(4),
        task(5, depends_on=[1], blocked_by=[]),  # its dependency is done: ready
    ]
    assert sorted(ids(suggest_next_tasks(tasks, today=TODAY))) == [4, 5]


def test_suggest_ranks_overdue_then_due_soon_then_undated() -> None:
    tasks = [task(1), task(2, due=5), task(3, due=-2), task(4, due=0)]
    assert ids(suggest_next_tasks(tasks, today=TODAY)) == [3, 4, 2, 1]


def test_more_overdue_ranks_higher() -> None:
    tasks = [task(1, due=-1), task(2, due=-6)]
    assert ids(suggest_next_tasks(tasks, today=TODAY)) == [2, 1]


def test_priority_breaks_an_otherwise_equal_pair() -> None:
    tasks = [task(1, priority="low"), task(2, priority="high"), task(3)]
    assert ids(suggest_next_tasks(tasks, today=TODAY)) == [2, 3, 1]


def test_a_task_that_unblocks_others_ranks_higher() -> None:
    tasks = [task(1), task(2), task(3, depends_on=[2]), task(4, depends_on=[2])]
    assert ids(suggest_next_tasks(tasks, today=TODAY)) == [2, 1]


def test_in_progress_ranks_higher_than_not_started() -> None:
    tasks = [task(1), task(2, status="in_progress")]
    assert ids(suggest_next_tasks(tasks, today=TODAY)) == [2, 1]


def test_full_ties_are_broken_by_due_date_then_id() -> None:
    # Same score: equal priority, both far in the future and undated.
    tasks = [task(5), task(3), task(9, due=60), task(7, due=30)]
    assert ids(suggest_next_tasks(tasks, today=TODAY)) == [7, 9, 3, 5]


def test_limit_caps_the_results() -> None:
    tasks = [task(i) for i in range(1, 11)]
    assert len(suggest_next_tasks(tasks, today=TODAY, limit=3)) == 3
    assert suggest_next_tasks(tasks, today=TODAY, limit=0) == []


def test_each_result_has_a_one_line_reason() -> None:
    tasks = [task(1, due=-3, priority="high"), task(2, depends_on=[1]), task(3)]
    first, plain = suggest_next_tasks(tasks, today=TODAY)
    assert first.reason == "3 days overdue · high priority · unblocks 1 task"
    assert plain.reason == "medium priority"
    assert "\n" not in first.reason


def test_reasons_name_today_tomorrow_and_in_progress() -> None:
    tasks = [task(1, due=0), task(2, due=1, status="in_progress"), task(3, due=-1)]
    reasons = {r.id: r.reason for r in suggest_next_tasks(tasks, today=TODAY)}
    assert reasons == {
        3: "1 day overdue · medium priority",
        1: "due today · medium priority",
        2: "due tomorrow · in progress · medium priority",
    }


# --- dependency_order -----------------------------------------------------------------------


def test_order_on_an_empty_list() -> None:
    result = dependency_order([])
    assert result.order == []
    assert result.cycle == []


def test_order_puts_dependencies_first_with_steps() -> None:
    tasks = [
        task(1, title="Write"),
        task(2, title="Figures"),
        task(3, title="Submit", depends_on=[1, 2]),
        task(4, title="Celebrate", depends_on=[3]),
    ]
    result = dependency_order(tasks)
    assert [(t.id, t.step) for t in result.order] == [(1, 1), (2, 1), (3, 2), (4, 3)]
    assert result.order[2].waits_on == [1, 2]
    assert result.cycle == []


def test_ready_tasks_are_ordered_by_due_date_then_priority_then_id() -> None:
    tasks = [task(1), task(2, priority="high"), task(3, due=2), task(4, due=1, priority="low")]
    assert [t.id for t in dependency_order(tasks).order] == [4, 3, 2, 1]


def test_done_tasks_and_their_edges_are_left_out() -> None:
    tasks = [task(1, status="done"), task(2, depends_on=[1], blocked_by=[])]
    result = dependency_order(tasks)
    assert [(t.id, t.step, t.waits_on) for t in result.order] == [(2, 1, [])]


def test_project_filter_ignores_case_and_outside_dependencies() -> None:
    tasks = [
        task(1, project="Banq"),
        task(2, project="other"),
        task(3, project="banq", depends_on=[1, 2]),
    ]
    result = dependency_order(tasks, project="BANQ")
    assert [(t.id, t.step, t.waits_on) for t in result.order] == [(1, 1, []), (3, 2, [1])]


def test_a_cycle_is_reported_and_the_rest_still_ordered() -> None:
    tasks = [
        task(1),
        task(2, depends_on=[3]),
        task(3, depends_on=[2]),
        task(4, depends_on=[2]),  # waits on the cycle, so it can't be ordered either
    ]
    result = dependency_order(tasks)
    assert [t.id for t in result.order] == [1]
    assert result.cycle == [2, 3, 4]
