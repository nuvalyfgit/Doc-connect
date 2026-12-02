"""Alembic environment (task P0-10).

The URL comes from app.config, which already normalises the `postgres://...` forms
that hosts hand out, so migrations and the app always target the same database.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app import models
from app.config import get_settings

# Importing the models registers every table on Base.metadata; without this,
# --autogenerate would cheerfully propose dropping all of them.
from app.db import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url)
target_metadata = Base.metadata


# Indexes defined as raw SQL in a migration rather than on a model. Autogenerate
# cannot see them in the metadata, so it would propose dropping them on every run --
# which would also make `alembic check` fail in CI and hide real drift behind noise.
_SQL_ONLY_INDEX_SUFFIXES = ("_trgm",)


def _include_object(obj, name, type_, reflected, compare_to):
    """Things autogenerate should not compare.

    PostGIS owns spatial_ref_sys, and the trigram indexes are expression indexes
    created in SQL (task P2-02) because SQLAlchemy cannot express `gin_trgm_ops`.
    """
    if type_ == "table":
        return name not in {"spatial_ref_sys"}
    if type_ == "index":
        return not (name and name.endswith(_SQL_ONLY_INDEX_SUFFIXES))
    return True


_OPTS = dict(  # noqa: C408 - keyword form reads better for a settings block
    target_metadata=target_metadata,
    include_object=_include_object,
    compare_type=True,
    compare_server_default=True,
    # SQLite cannot ALTER in place; batch mode rebuilds the table instead. Harmless
    # on Postgres, and it keeps the test database on the same migration path.
    render_as_batch=True,
)


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_OPTS,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, **_OPTS)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
