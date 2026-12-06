"""API server for the Playwright e2e tests (frontend/e2e). Started by playwright.config.ts.

Recreates a throwaway database (`aipm_e2e` on the dev Postgres, or E2E_DATABASE_URL),
migrates it, and serves the API on 127.0.0.1:8001 with a known test password. The agent uses
the keyword fake model (AGENT_FAKE_MODEL), so chat works without a Gemini key or any real
model call. The worker's scheduler runs in the same process, so rules fire and the
notification history fills; with no VAPID keys, every push is recorded as failed and nothing
leaves the machine. Never point it at a database you care about: it is dropped on every start.
"""

import os
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

E2E_PASSWORD = "e2e-password"  # matches frontend/e2e/helpers.ts; a test value, not a secret
PORT = int(os.environ.get("E2E_API_PORT", "8001"))
WEB_ORIGIN = os.environ.get("E2E_WEB_ORIGIN", "http://localhost:4174")


def _database_url() -> str:
    if url := os.environ.get("E2E_DATABASE_URL"):
        return url
    base = os.environ.get("DATABASE_URL", "postgresql+psycopg://aipm:aipm@127.0.0.1:5432/aipm")
    return make_url(base).set(database="aipm_e2e").render_as_string(hide_password=False)


def _recreate(url: str) -> None:
    import psycopg
    from psycopg import sql

    target = make_url(url)
    if not (target.database or "").endswith("_e2e"):
        raise SystemExit(f"Refusing to drop {target.database!r}: e2e databases end in _e2e")
    admin = target.set(drivername="postgresql", database="postgres")
    with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
        name = sql.Identifier(target.database or "")
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(name))


def main() -> None:
    url = _database_url()
    _recreate(url)

    from app.auth import hash_password

    os.environ.update(
        {
            "APP_ENV": "dev",
            "DATABASE_URL": url,
            "FEATURES": "tasks,chat,push,google,briefing",
            "APP_PASSWORD_HASH": hash_password(E2E_PASSWORD),
            "APP_ORIGINS": WEB_ORIGIN,
            "AGENT_FAKE_MODEL": "true",
            "GEMINI_API_KEY": "",
            "LLM_FALLBACK": "",
            "LANGSMITH_TRACING": "false",
            "MCP_BASE_URL": f"http://127.0.0.1:{PORT}/mcp",
            "VAPID_PUBLIC_KEY": "",
            "VAPID_PRIVATE_KEY": "",
            "VAPID_SUBJECT": "",
            # A fake OAuth client: Connect builds a consent URL, which the e2e tests intercept.
            # Nothing here can exchange a code, so Google is never called.
            "GOOGLE_CLIENT_ID": "e2e-client.apps.googleusercontent.com",
            "GOOGLE_CLIENT_SECRET": "e2e-client-secret",
            "TOKEN_ENCRYPTION_KEY": "ZTJlLW9ubHkta2V5LWUyZS1vbmx5LWtleS1lMmUtb24=",
        }
    )

    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")

    import asyncio

    from app.core.checkpoints import setup_checkpoints
    from app.db import run_async

    run_async(setup_checkpoints(url))

    from zoneinfo import ZoneInfo

    import uvicorn

    from app.config import get_settings
    from app.core.features import load_features
    from app.db import get_sessionmaker
    from app.main import create_app
    from app.worker import build_scheduler

    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=PORT))

    async def serve() -> None:
        settings = get_settings()
        features = load_features(settings.feature_names)
        scheduler = build_scheduler(features, get_sessionmaker(), ZoneInfo(settings.timezone))
        scheduler.start()
        try:
            await server.serve()
        finally:
            scheduler.shutdown(wait=False)

    # psycopg async needs a selector loop on Windows (app.db.run_async).
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(serve(), loop_factory=factory)


if __name__ == "__main__":
    main()
