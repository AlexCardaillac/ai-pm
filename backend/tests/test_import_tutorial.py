"""scripts/import_tutorial_db.py: the tutorial's pm.db is copied into Postgres, counts match."""

import importlib.util
import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import Event
from app.db import run_async
from app.features.tasks.models import Project, Task, TaskDependency
from conftest import truncate_all

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "import_tutorial_db.py"

# The tutorial's schema, verbatim from pm/db.py (docs/AI_PM_Tutorial.md).
TUTORIAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    project_id  INTEGER REFERENCES projects(id),
    status      TEXT NOT NULL DEFAULT 'todo'
                CHECK (status IN ('todo', 'in_progress', 'blocked', 'done')),
    priority    TEXT NOT NULL DEFAULT 'medium'
                CHECK (priority IN ('low', 'medium', 'high')),
    due_date    TEXT,            -- ISO date YYYY-MM-DD
    notes       TEXT DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dependencies (
    task_id       INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    depends_on_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, depends_on_id)
);
"""


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("import_tutorial_db", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()


@pytest.fixture
def pm_db(tmp_path: Path) -> Path:
    """A pm.db like the tutorial leaves it: ids with gaps, a NULL description, naive times."""
    path = tmp_path / "pm.db"
    conn = sqlite3.connect(path)
    conn.executescript(TUTORIAL_SCHEMA)
    conn.executemany(
        "INSERT INTO projects (id, name, description) VALUES (?, ?, ?)",
        [(1, "banq", "BANQ paper"), (3, "sonar", None)],
    )
    conn.executemany(
        """INSERT INTO tasks (id, title, project_id, status, priority, due_date, notes,
                              created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (1, "Draft SAS section", 1, "done", "high", "2026-06-05", "", "2026-06-01T09:00:00",
             "2026-06-04T17:30:00"),
            (2, "Reply to reviewers", 1, "todo", "high", "2026-06-12", "R2 first",
             "2026-06-01T09:05:00", "2026-06-01T09:05:00"),
            (5, "Rerun fits", 3, "blocked", "medium", None, None, "2026-06-02T10:00:00",
             "2026-06-02T10:00:00"),
            (6, "Water plants", None, "in_progress", "low", None, "", "2026-06-03T08:00:00",
             "2026-06-03T08:00:00"),
        ],
    )  # fmt: skip
    conn.executemany(
        "INSERT INTO dependencies (task_id, depends_on_id) VALUES (?, ?)", [(2, 1), (5, 2)]
    )
    conn.commit()
    conn.close()
    return path


async def test_import_moves_the_data_and_counts_match(pm_db: Path, session: AsyncSession) -> None:
    source, added = await script.import_file(pm_db)

    assert source == added
    assert (added.projects, added.tasks, added.dependencies) == (2, 4, 2)

    async with session.begin():
        tasks = {t.title: t for t in await session.scalars(select(Task))}
        projects = {p.id: p for p in await session.scalars(select(Project))}
        title = {t.id: t.title for t in tasks.values()}
        deps = {
            (title[d.task_id], title[d.depends_on_id])
            for d in await session.scalars(select(TaskDependency))
        }
        created_events = list(await session.scalars(select(Event)))

    draft = tasks["Draft SAS section"]
    assert projects[draft.project_id or 0].name == "banq"
    assert (draft.status, draft.priority, draft.due_date) == ("done", "high", date(2026, 6, 5))
    # Naive tutorial times are the owner's local time: Sydney is UTC+10 in June.
    assert draft.created_at == datetime(2026, 5, 31, 23, 0, tzinfo=UTC)
    assert draft.completed_at == datetime(2026, 6, 4, 7, 30, tzinfo=UTC)
    assert tasks["Reply to reviewers"].completed_at is None
    assert tasks["Rerun fits"].notes == ""
    assert tasks["Water plants"].project_id is None
    assert sorted(p.description for p in projects.values()) == ["", "BANQ paper"]
    assert deps == {
        ("Reply to reviewers", "Draft SAS section"),
        ("Rerun fits", "Reply to reviewers"),
    }
    assert [e.type for e in created_events] == ["task.created"] * 4
    assert all(e.payload["imported"] is True for e in created_events)


@pytest.fixture
def clean_database(database: str) -> Iterator[None]:
    yield
    run_async(truncate_all())


def test_cli_prints_matching_counts_then_refuses_a_second_import(
    pm_db: Path, clean_database: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main([str(pm_db)]) == 0
    first = capsys.readouterr()

    assert script.main([str(pm_db)]) == 1
    second = capsys.readouterr()

    assert "Counts match." in first.out
    assert "tasks" in first.out and "4" in first.out
    assert "Import refused" in second.err


def test_cli_reports_a_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert script.main([str(tmp_path / "nope.db")]) == 2
    assert "No such file" in capsys.readouterr().err
