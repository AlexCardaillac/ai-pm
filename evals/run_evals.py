"""Real-model agent evals. Run through `just evals --model <id>` (it runs from backend/).

Each case in `evals/cases.yaml` runs on a throwaway `aipm_evals` database: the runner empties
it, creates the case's seed tasks and fake calendar, sends the case's messages through the
real chat API (in-process, with the MCP servers in memory), answers any approval card, then
grades the tools that ran, the tasks left in the database, the events booked and the reply.
The calendar is always a FakeCalendar: evals never reach Google.

    just evals --model gemini-3.5-flash-lite
    just evals --model gemini-3.5-flash-lite --model gemini-3.6-flash   # one report, compared
    just evals --model gemini-3.6-flash --tag planning --case plan-sonar-order
    just evals --fake                                                    # plumbing check, free

A case whose run never finished is tried once more: after a 503 or a timeout at once, after a
rate limit in a minute (per-minute limits clear by then). A timeout that repeats is a failure
(the app stops runs at 90 s too); a 503 that repeats is an error, left out of the pass rate. A
rate limit that repeats means the daily quota is used up: that model stops, and the rest of its
cases are reported as not run.

The report goes to `evals/reports/<date>-<model>.md`. The exit code is 1 when a model passes
fewer than `--min-pass` (90%) of the cases that ran, or didn't run them all. Real models cost
quota (the free tier counts requests per day): run this by hand only, never from tests or CI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as clock
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
CASES_FILE = Path(__file__).resolve().parent / "cases.yaml"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
sys.path.insert(0, str(BACKEND))

EVAL_PASSWORD = "evals-password"  # the throwaway API's login; a test value, not a secret
ORIGIN = "http://evals.local"
REJECT_MESSAGE = "No, leave it as it is."
MAX_APPROVAL_ROUNDS = 4
# Seconds before trying a case again, by the kind of error that stopped its run.
RETRY_WAIT = {"rate_limited": 60.0, "unavailable": 10.0, "timeout": 3.0}

Json = dict[str, Any]


# --- cases -----------------------------------------------------------------------------------


@dataclass
class Case:
    id: str
    tags: list[str]
    turns: list[Json]
    expect: Json
    seed: list[Json] = field(default_factory=list[Json])
    calendar: list[Json] = field(default_factory=list[Json])


def load_cases(path: Path = CASES_FILE) -> list[Case]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cases: list[Case] = []
    seen: set[str] = set()
    for raw in data.get("cases") or []:
        case = Case(
            id=raw["id"],
            tags=list(raw.get("tags") or []),
            turns=list(raw["turns"]),
            expect=dict(raw.get("expect") or {}),
            seed=list(raw.get("seed") or []),
            calendar=list(raw.get("calendar") or []),
        )
        if case.id in seen:
            raise SystemExit(f"Duplicate case id {case.id!r} in {path.name}")
        if not {"routine", "planning"} & set(case.tags):
            raise SystemExit(f"Case {case.id!r} needs a `routine` or `planning` tag")
        seen.add(case.id)
        cases.append(case)
    return cases


def offset(value: object, today: date) -> date | None:
    """`3`, `"+3"`, `-2` -> a date relative to today; None stays None."""
    if value is None:
        return None
    return today + timedelta(days=int(str(value)))


def render(text: str, today: date) -> str:
    """`{+3}` -> "7 Dec" when today is 4 Dec: a date written as a person would."""

    def replace(match: re.Match[str]) -> str:
        day = today + timedelta(days=int(match.group(1)))
        return f"{day.day} {day:%b}"

    return re.sub(r"\{([+-]\d+)\}", replace, text)


# --- one run ---------------------------------------------------------------------------------


@dataclass
class Transcript:
    tools: list[str] = field(default_factory=list[str])
    approvals: int = 0
    reply: str = ""
    errors: list[str] = field(default_factory=list[str])


def parse_sse(body: str) -> Iterator[tuple[str, Json]]:
    for block in body.replace("\r\n", "\n").split("\n\n"):
        name, data = None, None
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
        if name and data is not None:
            yield name, data


def read_stream(body: str, transcript: Transcript) -> list[Json] | None:
    """Add a response's events to the transcript; return the approval actions, if any."""
    actions: list[Json] | None = None
    for event, data in parse_sse(body):
        if event == "token":
            transcript.reply += data["text"]
        elif event == "tool_start":
            transcript.tools.append(data["name"])
        elif event == "approval_required":
            transcript.approvals += 1
            actions = data["actions"]
        elif event == "error":
            transcript.errors.append(f"{data['code']}: {data['message']}")
    return actions


def error_kind(transcript: Transcript) -> str | None:
    """Why the run never finished: "rate_limited", "unavailable" (503) or "timeout"; else None."""
    codes = {error.partition(": ")[0]: error for error in transcript.errors}
    if "rate_limited" in codes:
        return "rate_limited"
    failed = codes.get("agent_failed", "")
    if "503" in failed or "UNAVAILABLE" in failed:
        return "unavailable"
    if "timeout" in codes:
        return "timeout"
    return None


def add_usage(first: Json, second: Json) -> Json:
    """Usage of two attempts at a case, added up (each attempt starts from an empty database)."""
    calls: dict[str, int] = dict(first.get("model_calls", {}))
    for model, count in second.get("model_calls", {}).items():
        calls[model] = calls.get(model, 0) + count
    return {
        "model_calls": calls,
        "input_tokens": first.get("input_tokens", 0) + second.get("input_tokens", 0),
        "output_tokens": first.get("output_tokens", 0) + second.get("output_tokens", 0),
    }


# --- grading ---------------------------------------------------------------------------------


def snapshot(tasks: list[Json]) -> list[tuple[Any, ...]]:
    titles = {task["id"]: task["title"] for task in tasks}
    return sorted(
        (
            task["title"],
            task["status"],
            task["priority"],
            task["due_date"],
            task["project"],
            tuple(sorted(titles.get(i, str(i)) for i in task["depends_on"])),
        )
        for task in tasks
    )


def find(tasks: list[Json], title: str) -> list[Json]:
    return [task for task in tasks if title.lower() in task["title"].lower()]


def check_task(check: Json, tasks: list[Json], today: date) -> list[str]:
    title = str(check["title"])
    found = find(tasks, title)
    if check.get("absent"):
        return [f'a task matching "{title}" is still there'] if found else []
    if len(found) != 1:
        return [f'{len(found)} tasks match "{title}", expected 1']
    task = found[0]
    failures: list[str] = []
    for key in ("status", "priority", "project"):
        if key in check and task[key] != check[key]:
            failures.append(f'"{task["title"]}" {key} is {task[key]!r}, expected {check[key]!r}')
    due = date.fromisoformat(task["due_date"]) if task["due_date"] else None
    if "due" in check and due != offset(check["due"], today):
        failures.append(f'"{task["title"]}" is due {due}, expected {offset(check["due"], today)}')
    if "due_between" in check:
        start, end = (offset(value, today) for value in check["due_between"])
        if due is None or start is None or end is None or not start <= due <= end:
            failures.append(f'"{task["title"]}" is due {due}, expected {start} to {end}')
    words = len(task["title"].split())
    if "title_max_words" in check and words > int(check["title_max_words"]):
        failures.append(
            f'"{task["title"]}" has {words} words, expected at most {check["title_max_words"]}'
        )
    notes = str(task["notes"])
    if check.get("notes_empty") and notes.strip():
        failures.append(f'"{task["title"]}" has notes {notes!r}, expected none')
    for needed in check.get("notes_mentions") or []:
        if str(needed).lower() not in notes.lower():
            failures.append(f'"{task["title"]}" notes {notes!r} don\'t mention "{needed}"')
    titles = {other["id"]: other["title"].lower() for other in tasks}
    waits_on = [titles.get(i, "") for i in task["depends_on"]]
    for needed in check.get("depends_on") or []:
        if not any(str(needed).lower() in other for other in waits_on):
            failures.append(f'"{task["title"]}" doesn\'t depend on "{needed}"')
    return failures


def check_booking(check: Json, booked: list[Any], today: date) -> list[str]:
    """One expected new event: summary substring, then day (+N), start ("HH:MM"), minutes,
    day_between [+a, +b]. Times are the owner's."""
    from app.core.clock import owner_tz

    summary = str(check["summary"]).lower()
    found = [event for event in booked if summary in event.summary.lower()]
    if len(found) != 1:
        return [f'{len(found)} new events match "{check["summary"]}", expected 1']
    event = found[0]
    start = event.start.astimezone(owner_tz())
    minutes = (event.end - event.start).total_seconds() / 60
    failures: list[str] = []
    if "day" in check and start.date() != (day := offset(check["day"], today)):
        failures.append(f'"{event.summary}" is on {start.date()}, expected {day}')
    if "day_between" in check:
        first, last = (offset(value, today) for value in check["day_between"])
        if first is None or last is None or not first <= start.date() <= last:
            failures.append(f'"{event.summary}" is on {start.date()}, expected {first} to {last}')
    if "start" in check and f"{start:%H:%M}" != check["start"]:
        failures.append(f'"{event.summary}" starts at {start:%H:%M}, expected {check["start"]}')
    if "minutes" in check and minutes != check["minutes"]:
        failures.append(f'"{event.summary}" lasts {minutes:g} minutes, expected {check["minutes"]}')
    return failures


def overlaps_busy(booked: list[Any], seeded: list[Any]) -> list[str]:
    return [
        f'"{new.summary}" overlaps "{old.summary}"'
        for new in booked
        for old in seeded
        if old.busy and new.start < old.end and new.end > old.start
    ]


def grade(
    expect: Json,
    transcript: Transcript,
    before: list[Json],
    after: list[Json],
    today: date,
    calendar: Any = None,
) -> list[str]:
    failures = list(transcript.errors)
    ran = set(transcript.tools)
    if missing := [tool for tool in expect.get("tools") or [] if tool not in ran]:
        failures.append(f"didn't call {', '.join(missing)}")
    if (wanted := expect.get("tools_any")) and not ran & set(wanted):
        failures.append(f"called none of {', '.join(wanted)}")
    if forbidden := sorted(ran & set(expect.get("no_tools") or [])):
        failures.append(f"called {', '.join(forbidden)}")
    if "approval" in expect and bool(transcript.approvals) != bool(expect["approval"]):
        failures.append("showed an approval card" if transcript.approvals else "asked no approval")
    if expect.get("unchanged") and snapshot(before) != snapshot(after):
        failures.append("changed the tasks")
    if "count" in expect and len(after) != expect["count"]:
        failures.append(f"{len(after)} tasks, expected {expect['count']}")
    for check in expect.get("tasks") or []:
        failures.extend(check_task(check, after, today))
    if calendar is not None:
        booked = calendar.created
        if "booked" in expect and len(booked) != expect["booked"]:
            failures.append(f"booked {len(booked)} events, expected {expect['booked']}")
        for check in expect.get("events") or []:
            failures.extend(check_booking(check, booked, today))
        seeded = [event for event in calendar.events if event.id.startswith("seed-")]
        failures.extend(overlaps_busy(booked, seeded))
    reply = transcript.reply.lower()
    for needed in expect.get("reply_mentions") or []:
        if str(needed).lower() not in reply:
            failures.append(f'the reply doesn\'t mention "{needed}"')
    if (pattern := expect.get("reply_matches")) and not re.search(pattern, reply, re.IGNORECASE):
        failures.append(f"the reply doesn't match /{pattern}/")
    if (pattern := expect.get("reply_excludes")) and (found := re.search(pattern, reply, re.I)):
        failures.append(f'the reply says "{found.group(0)}" (matches /{pattern}/)')
    if order := expect.get("reply_order"):
        positions = [reply.find(str(word).lower()) for word in order]
        if -1 in positions or positions != sorted(positions):
            failures.append(f"the reply doesn't name {' → '.join(order)} in that order")
    return failures


# --- the runner ------------------------------------------------------------------------------


@dataclass
class CaseResult:
    case: Case
    failures: list[str]
    transcript: Transcript
    seconds: float
    usage: Json
    attempts: int = 1
    # "rate_limited" or "unavailable" when even the last attempt never ran: not graded.
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and not self.failures


@dataclass
class ModelRun:
    model: str
    results: list[CaseResult] = field(default_factory=list[CaseResult])
    not_run: list[Case] = field(default_factory=list[Case])
    stopped: str | None = None  # why the model stopped before its last case

    def rate(self, tag: str | None = None) -> tuple[int, int]:
        """Passed and graded cases: errors and cases not run are left out."""
        chosen = [r for r in self.graded() if tag is None or tag in r.case.tags]
        return sum(r.passed for r in chosen), len(chosen)

    def graded(self) -> list[CaseResult]:
        return [r for r in self.results if r.error is None]

    def errors(self) -> list[CaseResult]:
        return [r for r in self.results if r.error is not None]

    @property
    def complete(self) -> bool:
        return not self.errors() and not self.not_run


def _database_url() -> str:
    if url := os.environ.get("EVALS_DATABASE_URL"):
        return url
    base = os.environ.get("DATABASE_URL", "postgresql+psycopg://aipm:aipm@127.0.0.1:5432/aipm")
    return make_url(base).set(database="aipm_evals").render_as_string(hide_password=False)


def _recreate(url: str) -> None:
    import psycopg
    from psycopg import sql

    target = make_url(url)
    if not (target.database or "").endswith("_evals"):
        raise SystemExit(f"Refusing to drop {target.database!r}: eval databases end in _evals")
    admin = target.set(drivername="postgresql", database="postgres")
    with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
        name = sql.Identifier(target.database or "")
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(name))


def configure(url: str, *, fake: bool) -> None:
    """Environment for the in-process API. Must run before anything imports app.config."""
    from app.auth import hash_password

    os.environ.update(
        {
            "APP_ENV": "dev",
            "DATABASE_URL": url,
            "FEATURES": "tasks,chat,push,google",
            "APP_PASSWORD_HASH": hash_password(EVAL_PASSWORD),
            "APP_ORIGINS": ORIGIN,
            "AGENT_FAKE_MODEL": "true" if fake else "false",
            # No fallback model, so a model's failures show as failures, and no quota notice.
            "LLM_FALLBACK": "",
            "PLANNING_DAILY_QUOTA": "100000",
            "LANGSMITH_TRACING": "false",
            "LANGCHAIN_TRACING_V2": "false",
            # The calendar is a FakeCalendar per case; nothing may reach Google.
            "GOOGLE_CLIENT_ID": "",
            "GOOGLE_CLIENT_SECRET": "",
            "TOKEN_ENCRYPTION_KEY": "",
        }
    )
    if fake:
        os.environ["GEMINI_API_KEY"] = ""

    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


Attempt = Callable[[Case], Awaitable[CaseResult]]


class Runner:
    def __init__(self, models: list[str], *, pause: float) -> None:
        self.models = models
        self.pause = pause

    async def run(self, cases: list[Case], url: str) -> list[ModelRun]:
        import httpx

        from app.core.checkpoints import setup_checkpoints
        from app.main import create_app

        await setup_checkpoints(url)
        app = create_app()
        runs: list[ModelRun] = []
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}, timeout=300
        ) as http:
            response = await http.post("/api/auth/login", json={"password": EVAL_PASSWORD})
            response.raise_for_status()
            default_agent = app.state.agent
            try:
                for model in self.models:
                    runs.append(await self.run_model(app, http, model, cases))
            finally:
                app.state.agent = default_agent
                await default_agent.aclose()
        return runs

    async def run_model(self, app: Any, http: Any, model: str, cases: list[Case]) -> ModelRun:
        from app.config import get_settings
        from app.core.agent import AgentRuntime
        from app.core.llm import build_models
        from app.core.mcp import in_process_targets

        settings = get_settings().model_copy(
            update={"llm_routine_model": model, "llm_planning_model": model}
        )
        agent = AgentRuntime(
            app.state.features,
            settings,
            models=build_models(settings),
            targets=in_process_targets(app.state.features),
        )
        app.state.agent = agent
        try:
            return await self.run_cases(model, cases, lambda case: self.run_case(app, http, case))
        finally:
            await agent.aclose()

    async def run_cases(self, model: str, cases: list[Case], attempt: Attempt) -> ModelRun:
        """Every case once (twice if its run never finished), until the quota runs out."""
        run = ModelRun(model)
        for index, case in enumerate(cases):
            if run.stopped:
                run.not_run.append(case)
                continue
            if index and self.pause:
                await asyncio.sleep(self.pause)
            result = await self.retrying(case, attempt)
            mark = "ERROR" if result.error else "pass" if result.passed else "FAIL"
            print(f"  {mark}  {case.id}  ({result.seconds:.1f}s)", flush=True)
            for failure in result.failures:
                print(f"        - {failure}", flush=True)
            run.results.append(result)
            if result.error == "rate_limited":
                run.stopped = f"still rate limited at {case.id} after a minute: quota used up"
                print(f"  {model} stopped: {run.stopped}", flush=True)
        return run

    async def retrying(self, case: Case, attempt: Attempt) -> CaseResult:
        """Run a case; if its run never finished (rate limit, 503, timeout), wait, run it again."""
        first = await attempt(case)
        kind = error_kind(first.transcript)
        if kind is None:
            return first
        wait = RETRY_WAIT[kind]
        print(f"  ...   {case.id}: {kind}, trying again in {wait:.0f}s", flush=True)
        await asyncio.sleep(wait)
        second = await attempt(case)
        second.attempts = 2
        second.seconds += first.seconds
        second.usage = add_usage(first.usage, second.usage)
        kind = error_kind(second.transcript)
        if kind in ("rate_limited", "unavailable"):
            second.error = kind
        return second

    async def run_case(self, app: Any, http: Any, case: Case) -> CaseResult:
        from sqlalchemy import text

        from app.core.clock import owner_today
        from app.db import Base, get_engine
        from app.features.chat.api import get_runs

        tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        async with get_engine().begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))

        from app.features.google.client import use_calendar

        today = owner_today()
        await seed(http, case.seed, today)
        calendar = await seed_calendar(http, case.calendar, today)
        before = (await http.get("/api/tasks")).json()
        started = time.perf_counter()
        transcript = Transcript()
        response = await http.post("/api/chat/threads", json={})
        thread = response.json()["id"]
        with use_calendar(calendar):
            for turn in case.turns:
                transcript.reply = ""
                body = {"text": render(str(turn["say"]), today), "plan": bool(turn.get("plan"))}
                response = await http.post(f"/api/chat/threads/{thread}/messages", json=body)
                if await self.answer(http, thread, turn, response, transcript):
                    transcript.errors.append("still waiting for approval after several rounds")
            runs = get_runs(_AppRequest(app))  # type: ignore[arg-type]
            await runs.wait_idle()
        seconds = time.perf_counter() - started
        after = (await http.get("/api/tasks")).json()
        usage = (await http.get("/api/chat/usage")).json()
        failures = grade(case.expect, transcript, before, after, today, calendar)
        return CaseResult(case, failures, transcript, seconds, usage)

    async def answer(
        self, http: Any, thread: str, turn: Json, response: Any, transcript: Transcript
    ) -> bool:
        """Read a reply, answering approval cards. True if the run is still waiting at the end."""
        approve = bool(turn.get("approve", False))
        decision: Json = (
            {"type": "approve"} if approve else {"type": "reject", "message": REJECT_MESSAGE}
        )
        for round_ in range(MAX_APPROVAL_ROUNDS + 1):
            if response.status_code != 200:
                transcript.errors.append(f"HTTP {response.status_code}: {response.text[:200]}")
                return False
            actions = read_stream(response.text, transcript)
            if actions is None:
                return False
            if round_ == MAX_APPROVAL_ROUNDS:
                break
            transcript.reply = ""
            response = await http.post(
                f"/api/chat/threads/{thread}/resume",
                json={"decisions": [decision for _ in actions]},
            )
        return True


class _AppRequest:
    def __init__(self, app: Any) -> None:
        self.app = app


async def seed_calendar(http: Any, events: list[Json], today: date) -> Any:
    """A FakeCalendar holding the case's events: {summary, day (+N), start and end ("HH:MM"),
    or all_day: true; busy: false for "show as free"}. Every day is a working day, so a case
    doesn't depend on the weekday it runs on."""
    from app.core.clock import owner_tz
    from app.features.google.client import CalendarEvent
    from app.features.google.fake import FakeCalendar

    hours = {"work_start": "09:00", "work_end": "17:30", "work_days": list(range(7))}
    (await http.put("/api/google/settings", json=hours)).raise_for_status()
    tz = owner_tz()
    seeded: list[CalendarEvent] = []
    for n, raw in enumerate(events):
        day = offset(raw["day"], today)
        assert day is not None
        if raw.get("all_day"):
            start = datetime.combine(day, clock(), tzinfo=tz)
            end = datetime.combine(day + timedelta(days=1), clock(), tzinfo=tz)
        else:
            start = datetime.combine(day, clock.fromisoformat(raw["start"]), tzinfo=tz)
            end = datetime.combine(day, clock.fromisoformat(raw["end"]), tzinfo=tz)
        seeded.append(
            CalendarEvent(
                id=f"seed-{n}",
                summary=str(raw["summary"]),
                start=start,
                end=end,
                all_day=bool(raw.get("all_day")),
                busy=bool(raw.get("busy", True)),
                description=str(raw.get("description", "")),
            )
        )
    return FakeCalendar(events=seeded)


async def seed(http: Any, tasks: list[Json], today: date) -> None:
    ids: dict[str, int] = {}
    for task in tasks:
        body: Json = {"title": task["title"]}
        for key in ("project", "priority", "status", "notes"):
            if key in task:
                body[key] = task[key]
        if (due := offset(task.get("due"), today)) is not None:
            body["due_date"] = due.isoformat()
        response = await http.post("/api/tasks", json=body)
        response.raise_for_status()
        ids[task["title"]] = response.json()["id"]
    for task in tasks:
        for needed in task.get("depends_on") or []:
            matches = [i for title, i in ids.items() if str(needed).lower() in title.lower()]
            if len(matches) != 1:
                raise SystemExit(f'Seed dependency "{needed}" matches {len(matches)} tasks')
            response = await http.post(
                f"/api/tasks/{ids[task['title']]}/dependencies", json={"depends_on_id": matches[0]}
            )
            response.raise_for_status()


# --- the report ------------------------------------------------------------------------------


def percent(passed: int, total: int) -> str:
    return f"{passed}/{total} ({passed / total:.0%})" if total else "none"


def report(
    runs: list[ModelRun], cases: list[Case], *, source: str, threshold: float, today: date
) -> str:
    tags = sorted({tag for case in cases for tag in case.tags}, key=_tag_order)
    names = [run.model for run in runs]
    lines = [
        f"# Agent evals, {today.isoformat()}",
        "",
        f"{len(cases)} cases from `{source}`. Pass mark: {threshold:.0%} of the cases that ran.",
        "Each model answers on both routes (no fallback model). A case whose run never finished",
        "(rate limit, 503, timeout) is tried once more; a 503 or rate limit that repeats is an",
        "error, left out of the pass rate.",
        "",
        "## Pass rates",
        "",
        "| Tag | " + " | ".join(f"`{name}`" for name in names) + " |",
        "| --- |" + " --- |" * len(names),
    ]
    for tag in [*tags, None]:
        label = "**all**" if tag is None else tag
        lines.append(f"| {label} | " + " | ".join(percent(*run.rate(tag)) for run in runs) + " |")
    if any(not run.complete for run in runs):
        lines.append(
            "| errors, not run | "
            + " | ".join(f"{len(run.errors())}, {len(run.not_run)}" for run in runs)
            + " |"
        )
    stops = [f"- `{run.model}` stopped: {run.stopped}." for run in runs if run.stopped]
    if stops:
        lines += ["", *stops]
    lines += [
        "",
        "## Cost",
        "",
        "| Model | Requests | Input tokens | Output tokens | Time |",
        "| --- | --- | --- | --- | --- |",
    ]
    for run in runs:
        requests = sum(sum(r.usage.get("model_calls", {}).values()) for r in run.results)
        tokens_in = sum(r.usage.get("input_tokens", 0) for r in run.results)
        tokens_out = sum(r.usage.get("output_tokens", 0) for r in run.results)
        seconds = sum(r.seconds for r in run.results)
        lines.append(
            f"| `{run.model}` | {requests} | {tokens_in} | {tokens_out} | {seconds:.0f}s |"
        )
    lines += [
        "",
        "## Cases",
        "",
        "| Case | Tags | " + " | ".join(f"`{name}`" for name in names) + " |",
        "| --- | --- |" + " --- |" * len(names),
    ]
    by_model = [{r.case.id: r for r in run.results} for run in runs]
    for case in cases:
        marks = [case_mark(results.get(case.id)) for results in by_model]
        lines.append(f"| {case.id} | {', '.join(case.tags)} | " + " | ".join(marks) + " |")
    for run in runs:
        failed = [r for r in run.results if not r.passed]
        if not failed:
            continue
        lines += ["", f"## Failures and errors: `{run.model}`", ""]
        for result in failed:
            reply = " ".join(result.transcript.reply.split())
            reply = reply if len(reply) <= 300 else f"{reply[:300]}…"
            error = f" (error: {result.error})" if result.error else ""
            heading = f"### {result.case.id}{error}"
            tried = ["- Tried twice"] if result.attempts > 1 else []
            lines += [
                heading,
                "",
                *tried,
                *[f"- {failure}" for failure in result.failures],
                f"- Tools: {', '.join(result.transcript.tools) or 'none'}",
                f"- Reply: {reply or '(none)'}",
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"


def case_mark(result: CaseResult | None) -> str:
    if result is None:
        return "not run"
    if result.error:
        return f"error ({result.error})"
    mark = "pass" if result.passed else "**fail**"
    return f"{mark} (2nd try)" if result.attempts > 1 else mark


def _tag_order(tag: str) -> tuple[int, str]:
    return ({"routine": 0, "planning": 1}.get(tag, 2), tag)


def report_path(models: list[str], today: date) -> Path:
    slug = "-vs-".join(re.sub(r"[^\w.-]+", "_", model) for model in models)
    return REPORTS_DIR / f"{today.isoformat()}-{slug}.md"


# --- main ------------------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Real-model agent evals.", formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--model", action="append", default=[], help="model id; repeat to compare models"
    )
    parser.add_argument(
        "--fake", action="store_true", help="use the keyword fake model (checks the plumbing)"
    )
    parser.add_argument("--tag", action="append", default=[], help="only cases with this tag")
    parser.add_argument("--case", action="append", default=[], help="only this case id")
    parser.add_argument("--cases", type=Path, default=CASES_FILE, help="case file to run")
    parser.add_argument("--pause", type=float, help="seconds between cases (default 3, fake 0)")
    parser.add_argument("--min-pass", type=float, default=0.9, help="pass mark (default 0.9)")
    args = parser.parse_args()

    if args.fake == bool(args.model):
        parser.error("give --model <id> (repeatable) or --fake")
    models: list[str] = ["fake"] if args.fake else args.model
    cases = [
        case
        for case in load_cases(args.cases)
        if (not args.tag or set(args.tag) & set(case.tags))
        and (not args.case or case.id in args.case)
    ]
    if not cases:
        parser.error("no case matches --tag/--case")

    url = _database_url()
    _recreate(url)
    configure(url, fake=args.fake)

    from app.config import get_settings
    from app.core.clock import owner_today
    from app.db import run_async

    if not args.fake and get_settings().gemini_api_key is None:
        raise SystemExit("GEMINI_API_KEY is not set (in .env or the environment).")
    pause = args.pause if args.pause is not None else (0.0 if args.fake else 3.0)
    print(f"{len(cases)} cases, models: {', '.join(models)}", flush=True)
    runner = Runner(models, pause=pause)
    runs = run_async(runner.run(cases, url))

    today = owner_today()
    path = report_path(models, today)
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        report(runs, cases, source=args.cases.name, threshold=args.min_pass, today=today),
        encoding="utf-8",
    )
    print(f"\nReport: {path.relative_to(ROOT)}")
    failing = False
    for run in runs:
        passed, total = run.rate()
        errors = len(run.errors())
        missing = f", {errors} error{'' if errors == 1 else 's'}, {len(run.not_run)} not run"
        print(f"  {run.model}: {percent(passed, total)}{missing if not run.complete else ''}")
        failing |= passed < args.min_pass * total or not run.complete
    return 1 if failing else 0


if __name__ == "__main__":
    raise SystemExit(main())
