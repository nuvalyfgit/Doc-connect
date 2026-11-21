from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()

engine = create_async_engine(settings.database_url, echo=False, future=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def create_all() -> None:
    from app import models  # noqa: F401  (register tables)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)


# Columns added after the first release. create_all() never alters existing tables.
_NEW_COLUMNS = {
    "appointments": {
        "prev_status": "VARCHAR(20)",
        "undo_until": "TIMESTAMP",
        "reminded_day_at": "TIMESTAMP",
        "reminded_soon_at": "TIMESTAMP",
        "video_room_id": "VARCHAR(64)",
        "video_consent_at": "TIMESTAMP",
        "patient_joined_at": "TIMESTAMP",
        "doctor_joined_at": "TIMESTAMP",
    },
    "prescriptions": {
        "status": "VARCHAR(10) DEFAULT 'final'",
        "version": "INTEGER DEFAULT 1",
        "finalized_at": "TIMESTAMP",
    },
    "doctors": {
        "hpr_id": "VARCHAR(20)",
        "registration_year": "INTEGER",
        "identity_method": "VARCHAR(20)",
        "submitted_at": "TIMESTAMP",
        "review_note": "VARCHAR(300)",
        "system_of_medicine": "VARCHAR(20)",
        "profile_status": "VARCHAR(20)",
        "profile_note": "VARCHAR(400)",
        "registry_result": "VARCHAR(20)",
        "registry_note": "VARCHAR(300)",
        "registry_checked_at": "TIMESTAMP",
        "digilocker_unavailable": "BOOLEAN",
        "decided_by": "INTEGER",
        "appeal_note": "VARCHAR(400)",
        "appealed_at": "TIMESTAMP",
    },
}


def _add_missing_columns(sync_conn) -> None:
    from sqlalchemy import inspect, text

    insp = inspect(sync_conn)
    for table, cols in _NEW_COLUMNS.items():
        have = {c["name"] for c in insp.get_columns(table)}
        for name, ddl in cols.items():
            if name not in have:
                sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
