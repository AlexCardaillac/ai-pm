"""Copy the tutorial's SQLite `pm.db` into Postgres. Run through `just import-tutorial <path>`.

The tutorial stored naive local timestamps (`datetime.now()`); they are read as the owner's
timezone (`TIMEZONE`) and stored in UTC. The import refuses to run if Postgres already has
tasks. It prints the counts on both sides and exits with 1 if they differ.
"""

import argparse
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.clock import owner_local_to_utc
from app.core.errors import AppError
from app.db import get_engine, get_sessionmaker, run_async
from app.features.tasks import service
from app.features.tasks.schemas import ImportCounts


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else owner_local_to_utc(parsed)


def read_tutorial_db(path: Path) -> service.TutorialData:
    """Read projects, tasks and dependencies with the tutorial's `pm/db.py` schema."""
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        projects = [
            service.TutorialProject(
                id=row["id"], name=row["name"], description=row["description"] or ""
            )
            for row in conn.execute("SELECT id, name, description FROM projects ORDER BY id")
        ]
        tasks = [
            service.TutorialTask(
                id=row["id"],
                title=row["title"],
                project_id=row["project_id"],
                status=row["status"],
                priority=row["priority"],
                due_date=date.fromisoformat(row["due_date"]) if row["due_date"] else None,
                notes=row["notes"] or "",
                created_at=_timestamp(row["created_at"]),
                updated_at=_timestamp(row["updated_at"]),
            )
            for row in conn.execute("SELECT * FROM tasks ORDER BY id")
        ]
        dependencies: list[tuple[int, int]] = [
            (row["task_id"], row["depends_on_id"])
            for row in conn.execute("SELECT task_id, depends_on_id FROM dependencies")
        ]
    finally:
        conn.close()
    return service.TutorialData(projects=projects, tasks=tasks, dependencies=dependencies)


def source_counts(data: service.TutorialData) -> ImportCounts:
    return ImportCounts(
        projects=len(data.projects), tasks=len(data.tasks), dependencies=len(data.dependencies)
    )


async def import_file(path: Path) -> tuple[ImportCounts, ImportCounts]:
    """Import `path`. Returns (SQLite counts, rows added to Postgres)."""
    data = read_tutorial_db(path)
    try:
        async with get_sessionmaker()() as session:
            before = await service.counts(session)
            after = await service.import_tutorial(session, data)
    finally:
        await get_engine().dispose()
    added = ImportCounts(
        projects=after.projects - before.projects,
        tasks=after.tasks - before.tasks,
        dependencies=after.dependencies - before.dependencies,
    )
    return source_counts(data), added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="the tutorial's pm.db")
    args = parser.parse_args(argv)
    path: Path = args.path
    if not path.is_file():
        print(f"No such file: {path}", file=sys.stderr)
        return 2

    try:
        source, added = run_async(import_file(path))
    except AppError as exc:
        print(f"Import refused: {exc}", file=sys.stderr)
        return 1

    print(f"{'':14}{'pm.db':>8}{'imported':>10}")
    for field in ("projects", "tasks", "dependencies"):
        print(f"{field:14}{getattr(source, field):>8}{getattr(added, field):>10}")
    if source != added:
        # Usually a project whose name differs only by case from another one (names are
        # case-insensitively unique in Postgres), so its tasks were merged into one project.
        print("Counts differ: check the projects listed above.", file=sys.stderr)
        return 1
    print("Counts match.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
