from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()


def _engine_options() -> dict:
    """Pool and timeout settings (tasks P0-30, P0-31).

    pool_pre_ping is the one that matters most in practice: hosting that sleeps an idle
    service drops its connections, so without a liveness check the first request after
    a wake fails on a dead connection.
    """
    opts: dict = {
        "echo": False,
        "future": True,
        "pool_pre_ping": True,
        "pool_recycle": settings.db_pool_recycle_seconds,
    }
    if settings.database_url.startswith("sqlite"):
        # SQLite uses a non-queue pool, which takes none of the sizing arguments, and
        # has no server-side statement timeout.
        return opts
    opts.update(
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        # asyncpg applies these per connection. A runaway query is cancelled instead of
        # holding a pool slot until something else gives up.
        connect_args={
            "server_settings": {
                "statement_timeout": str(settings.db_statement_timeout_ms),
                "idle_in_transaction_session_timeout": str(settings.db_statement_timeout_ms * 4),
                "application_name": f"docconnect-{settings.env}",
            }
        },
    )
    return opts


engine = create_async_engine(settings.database_url, **_engine_options())
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def create_all() -> None:
    """Create any missing tables straight from the models.

    For local development and the test suite only. Deployed environments run
    `alembic upgrade head` instead (task P0-10), which is also the only thing that can
    rename a column, change a type or backfill data.

    The `_add_missing_columns()` shim that used to run here is gone (task P0-11): it
    could only ever ADD columns, and it added `prescriptions.status` with a server
    default of 'final' while the model's default is 'draft' — so a prescription the
    doctor had merely drafted could be shown to the patient as released.
    """
    from app import models  # noqa: F401  (register tables)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
