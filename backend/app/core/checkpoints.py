"""LangGraph's Postgres checkpointer: the agent's memory, keyed by chat thread id.

Its tables (checkpoints, checkpoint_blobs, checkpoint_writes, checkpoint_migrations) are
created and upgraded by the library's own `setup()`, not by Alembic. `just migrate` runs
`python -m app.core.checkpoints` after `alembic upgrade head`, and Alembic autogenerate
ignores these tables (alembic/env.py). See docs/DECISIONS.md.
"""

from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db import run_async

CHECKPOINT_TABLES = frozenset(
    {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}
)

# The settings LangGraph's Postgres saver requires on every connection.
CONNECTION_KWARGS: dict[str, Any] = {
    "autocommit": True,
    "prepare_threshold": 0,
    "row_factory": dict_row,
}


def conninfo(database_url: str) -> str:
    """psycopg wants a plain postgresql:// URL, not SQLAlchemy's postgresql+psycopg://."""
    return make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)


async def setup_checkpoints(database_url: str) -> None:
    connection = await AsyncConnection.connect(conninfo(database_url), **CONNECTION_KWARGS)
    async with connection:
        await AsyncPostgresSaver(connection).setup()  # pyright: ignore[reportArgumentType]


async def open_saver(database_url: str, *, max_size: int = 5) -> AsyncPostgresSaver:
    """A saver on its own small connection pool; close it with `close_saver`."""
    pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
        conninfo(database_url), kwargs=CONNECTION_KWARGS, max_size=max_size, open=False
    )
    await pool.open()
    return AsyncPostgresSaver(pool)  # pyright: ignore[reportArgumentType]


async def close_saver(saver: AsyncPostgresSaver) -> None:
    conn: object = saver.conn
    if isinstance(conn, AsyncConnectionPool):
        await conn.close()


if __name__ == "__main__":
    run_async(setup_checkpoints(get_settings().database_url))
    print("Checkpoint tables are up to date.")
