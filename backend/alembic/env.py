"""Alembic environment. The database URL comes from app.config, never from alembic.ini.

From Milestone 1, each enabled feature's models are imported here through the feature
registry, so they register on `Base.metadata` and autogenerate can see them.
"""

from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.config import get_settings
from app.core.checkpoints import CHECKPOINT_TABLES
from app.core.events import EVENT_MODELS
from app.core.features import discover_feature_names, load_features
from app.core.notifications import NOTIFICATION_MODELS
from app.db import Base, run_async

config = context.config
settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)

# Register every table on Base.metadata: core tables, then the models of EVERY feature
# package, enabled or not (importing a feature package imports its models). Loading only the
# enabled ones would make autogenerate drop a disabled feature's tables.
core_tables = (*EVENT_MODELS, *NOTIFICATION_MODELS)  # importing a core module registers them
load_features(discover_feature_names())

# Tests run migrations in-process and keep their own logging setup.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    """LangGraph creates and upgrades its checkpoint tables itself (app.core.checkpoints)."""
    table = getattr(obj, "table", None) if type_ != "table" else obj
    table_name = name if type_ == "table" else getattr(table, "name", None)
    return table_name not in CHECKPOINT_TABLES


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of running it (`alembic upgrade head --sql`)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=target_metadata, include_object=include_object
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    run_async(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
