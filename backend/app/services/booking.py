"""Shared booking rules: commission, walk-in tokens, doctor slugs, waitlist offers."""

import re
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import (
    Appointment,
    AppointmentSource,
    AppointmentStatus,
    BookingChannel,
    Doctor,
    PatientProfile,
    Practice,
    WaitlistEntry,
    WaitlistStatus,
)
from app.services.clock import now_local
from app.services.notify import notify

WALK_IN_TOKEN_START = 101


def commission_for(fee: int, channel: BookingChannel) -> int:
    if channel != BookingChannel.marketplace:
        return 0
    return round(fee * get_settings().marketplace_commission_pct / 100)


async def next_walk_in_token(db: AsyncSession, practice_id: int, day: date) -> int:
    last = await db.scalar(
        select(func.max(Appointment.token_no)).where(
            Appointment.practice_id == practice_id,
            Appointment.visit_date == day,
            Appointment.source == AppointmentSource.walk_in,
        )
    )
    return (last or WALK_IN_TOKEN_START - 1) + 1


async def create_walk_in(
    db: AsyncSession,
    practice: Practice,
    profile: PatientProfile,
    *,
    code: str,
    reason: str = "",
    booked_by_user_id: int | None = None,
) -> Appointment:
    now = now_local()
    appt = Appointment(
        code=code,
        practice_id=practice.id,
        doctor_id=practice.doctor_id,
        patient_profile_id=profile.id,
        booked_by_user_id=booked_by_user_id,
        mode=practice.mode,
        source=AppointmentSource.walk_in,
        channel=BookingChannel.clinic,
        commission=0,
        status=AppointmentStatus.checked_in,
        visit_date=now.date(),
        token_no=await next_walk_in_token(db, practice.id, now.date()),
        fee=practice.fee,
        reason=reason.strip(),
        checked_in_at=now,
    )
    db.add(appt)
    return appt


def slugify(name: str) -> str:
    name = re.sub(r"^dr\.?\s+", "", name.strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "doctor"


async def unique_doctor_slug(db: AsyncSession, name: str) -> str:
    base = slugify(name)
    slug, n = base, 1
    while await db.scalar(select(Doctor.id).where(Doctor.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


async def offer_freed_slot(db: AsyncSession, appt: Appointment, doctor_name: str) -> int:
    """A booked slot just opened up. Tell everyone waiting for one on or before that day.

    Everyone is told at once; whoever books first gets it (the slot engine's
    unique index settles any race). Returns how many people were told.
    """
    if not appt.start_at or appt.start_at <= now_local():
        return 0
    entries = list(
        await db.scalars(
            select(WaitlistEntry).where(
                WaitlistEntry.practice_id == appt.practice_id,
                WaitlistEntry.status == WaitlistStatus.active,
                WaitlistEntry.latest_date >= appt.visit_date,
            )
        )
    )
    when = appt.start_at.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
    link = f"/doctors/{appt.doctor_id}?practice={appt.practice_id}&slot={appt.start_at.isoformat()}"
    for e in entries:
        if e.profile_id == appt.patient_profile_id:
            continue
        await notify(db, e.user_id, "slot_open", f"A slot just opened with {doctor_name}", f"{when}. First to book gets it.", link)
        e.last_notified_at = now_local()
    return len(entries)


async def close_waitlist_for_booking(db: AsyncSession, practice_id: int, profile_id: int, day: date) -> None:
    for e in await db.scalars(
        select(WaitlistEntry).where(
            WaitlistEntry.practice_id == practice_id,
            WaitlistEntry.profile_id == profile_id,
            WaitlistEntry.status == WaitlistStatus.active,
        )
    ):
        if day <= e.latest_date:
            e.status = WaitlistStatus.booked
