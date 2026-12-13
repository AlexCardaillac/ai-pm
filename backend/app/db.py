"""Database engine, sessions and the declarative Base shared by all features."""

import asyncio
import sys
from collections.abc import AsyncIterator, Coroutine
from functools import lru_cache
from typing import Any

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import get_settings

# Stable constraint names, so Alembic autogenerate produces reviewable migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def run_async[T](main: Coroutine[Any, Any, T]) -> T:
    """asyncio.run for CLI entry points (Alembic, scripts).

    psycopg's async mode can't use Windows' default Proactor loop; use a selector loop there.
    """
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    return asyncio.run(main, loop_factory=factory)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    if settings.app_env == "test":
        # Each test runs on its own event loop; pooled connections can't cross loops.
        return create_async_engine(settings.database_url, poolclass=NullPool)
    return create_async_engine(settings.database_url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    Each public service function is one transaction (`async with session.begin()`),
    so the session must not be used outside service calls.
    """
    async with get_sessionmaker()() as session:
        yield session
