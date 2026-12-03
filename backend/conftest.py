"""Shared pytest fixtures.

Tests that need Postgres request `session`, `client` or `auth_client`. The `aipm_test`
database is recreated once per run by applying the real Alembic migrations, so every
run also tests the migrations. Pure tests (e.g. the quick-add parser) need no database.
"""

import os

from argon2 import PasswordHasher
from sqlalchemy.engine import make_url

TEST_PASSWORD = "correct horse battery staple"
TEST_ORIGIN = "http://testserver"


def _test_database_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    base = os.environ.get("DATABASE_URL", "postgresql+psycopg://aipm:aipm@127.0.0.1:5432/aipm")
    return make_url(base).set(database="aipm_test").render_as_string(hide_password=False)


# Must run before anything imports app.config (env vars beat the .env file).
os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": _test_database_url(),
        "TIMEZONE": "Australia/Sydney",
        "FEATURES": "tasks",
        "APP_ORIGINS": TEST_ORIGIN,
        "APP_PASSWORD_HASH": PasswordHasher().hash(TEST_PASSWORD),
    }
)

import asyncio  # noqa: E402
import sys  # noqa: E402
from collections.abc import AsyncIterator, Callable, Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import httpx  # noqa: E402
import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from alembic import command  # noqa: E402
from app.db import Base, get_engine, get_sessionmaker  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent

if sys.platform == "win32":
    # psycopg's async mode can't use Windows' default Proactor loop.
    def pytest_asyncio_loop_factories(
        config: pytest.Config, item: pytest.Item
    ) -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
        return {"selector": asyncio.SelectorEventLoop}


def _recreate_database(url: str) -> None:
    target = make_url(url)
    admin = target.set(drivername="postgresql", database="postgres")
    conninfo = admin.render_as_string(hide_password=False)
    with psycopg.connect(conninfo, autocommit=True) as conn:
        name = sql.Identifier(target.database or "aipm_test")
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(name))


@pytest.fixture(scope="session")
def database() -> Iterator[str]:
    url = os.environ["DATABASE_URL"]
    try:
        _recreate_database(url)
    except psycopg.OperationalError as exc:
        pytest.exit(f"Postgres is not reachable for tests ({exc}). Run `just db-up`.", 2)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    yield url


async def truncate_all() -> None:
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    if tables:
        async with get_engine().begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
async def session(database: str) -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as db_session:
        yield db_session
    await truncate_all()


@pytest.fixture
def app(database: str) -> FastAPI:
    from app.main import create_app

    return create_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url=TEST_ORIGIN, headers={"Origin": TEST_ORIGIN}
    ) as http:
        yield http
    await truncate_all()


@pytest.fixture
async def auth_client(client: httpx.AsyncClient) -> httpx.AsyncClient:
    response = await client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert response.status_code == 200, response.text
    return client
