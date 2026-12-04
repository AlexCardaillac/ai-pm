"""The tasks feature's notification rules (docs/PLAN.md, Rules in v1). Overdue tasks are left
to the morning briefing on purpose: one nagging push per overdue task gets the app muted."""

from datetime import timedelta

from app.core.notifications import Candidate, RuleContext
from app.features.tasks import service

REMINDER_WINDOW = timedelta(hours=24)
MAX_TITLES = 4


def list_titles(titles: list[str]) -> str:
    """'A, B, C and 2 more'."""
    shown = ", ".join(titles[:MAX_TITLES])
    extra = len(titles) - MAX_TITLES
    return f"{shown} and {extra} more" if extra > 0 else shown


class DueTomorrow:
    name = "tasks.due_tomorrow"
    label = "Tasks due tomorrow (17:00)"
    schedule: str | None = "0 17 * * *"
    events: frozenset[str] = frozenset()

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]:
        tomorrow = ctx.today + timedelta(days=1)
        async with ctx.sessionmaker() as session:
            tasks = await service.open_tasks_due_on(session, tomorrow)
        if not tasks:
            return []
        return [
            Candidate(
                dedupe_key=f"due_tomorrow:{tomorrow.isoformat()}",
                title="Due tomorrow" if len(tasks) == 1 else f"{len(tasks)} tasks due tomorrow",
                body=list_titles([task.title for task in tasks]),
                url="/today",
            )
        ]


class Reminder:
    name = "tasks.reminder"
    label = "Task reminders"
    schedule: str | None = "*/5 * * * *"
    events: frozenset[str] = frozenset()

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]:
        async with ctx.sessionmaker() as session:
            tasks = await service.due_reminders(
                session, now=ctx.now, since=ctx.now - REMINDER_WINDOW
            )
        candidates: list[Candidate] = []
        for task in tasks:
            assert task.remind_at is not None
            due = f"Due {task.due_date:%a %d %b}" if task.due_date else "Reminder"
            candidates.append(
                Candidate(
                    dedupe_key=f"remind:{task.id}:{task.remind_at.isoformat()}",
                    title=task.title,
                    body=f"{due} · {task.project}" if task.project else due,
                    url=f"/tasks/{task.id}",
                    tag=f"remind:{task.id}",
                )
            )
        return candidates


class Unblocked:
    name = "tasks.unblocked"
    label = "A task is unblocked"
    schedule: str | None = None
    events: frozenset[str] = frozenset({"task.unblocked"})

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]:
        if ctx.event is None:
            return []
        task_id = int(ctx.event.payload["task_id"])
        return [
            Candidate(
                dedupe_key=f"unblocked:{task_id}",
                title=f"Unblocked: {ctx.event.payload['title']}",
                body="Everything it waited on is done.",
                url=f"/tasks/{task_id}",
            )
        ]


RULES = (DueTomorrow(), Reminder(), Unblocked())
