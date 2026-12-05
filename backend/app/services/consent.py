"""Consent records. One row per grant; revoking stamps revoked_at. Nothing is deleted."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Consent
from app.services.clock import now_local

VERSION = "2026-11"  # bump when the consent text changes
# doctor_telemedicine: a doctor accepting the telemedicine duties before offering video
# (product review 3.8). telemedicine (no prefix) is the patient's consent to a video visit.
PURPOSES = ("care", "notifications", "emr_sync", "telemedicine", "doctor_terms", "doctor_telemedicine")


async def has(db: AsyncSession, user_id: int, purpose: str) -> bool:
    return bool(
        await db.scalar(
            select(Consent.id).where(
                Consent.user_id == user_id, Consent.purpose == purpose, Consent.revoked_at.is_(None)
            )
        )
    )


async def grant(db: AsyncSession, user_id: int, purpose: str) -> None:
    if not await has(db, user_id, purpose):
        db.add(Consent(user_id=user_id, purpose=purpose, version=VERSION, granted_at=now_local()))


async def revoke(db: AsyncSession, user_id: int, purpose: str) -> None:
    for c in await db.scalars(
        select(Consent).where(
            Consent.user_id == user_id, Consent.purpose == purpose, Consent.revoked_at.is_(None)
        )
    ):
        c.revoked_at = now_local()
