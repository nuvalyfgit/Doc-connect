"""Shared booking rules: commission, walk-in tokens, doctor slugs, waitlist offers."""

import re
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Appointment,
    AppointmentSource,
    AppointmentStatus,
    BookingChannel,
    Doctor,
    PatientProfile,
    Practice,
    ScheduleRule,
    WaitlistEntry,
    WaitlistStatus,
)
from app.services import features, platform_settings
from app.services.clock import now_local
from app.services.notify import notify
from app.services.slots import day_slots

WALK_IN_TOKEN_START = 101


async def commission_for(db: AsyncSession, fee: int, channel: BookingChannel) -> int:
    """The platform's cut in rupees, at today's rate.

    Async because the rate is an admin-editable platform setting rather than an
    environment variable (see services/platform_settings.py). Only a marketplace
    booking reads it: every other channel is zero by definition, so a walk-in pays no
    query for the privilege.

    The result is stored on the appointment, so changing the rate later never alters
    what an existing booking owes.
    """
    if channel != BookingChannel.marketplace:
        return 0
    pct = await platform_settings.get_int(db, "marketplace_commission_pct")
    return round(fee * pct / 100)


async def lock_token_allocation(db: AsyncSession, practice_id: int, day: date) -> None:
    """Serialise walk-in token allocation for one practice on one day (task P0-25).

    The token is MAX+1, a read-then-write: without a lock, concurrent walk-ins all read
    the same MAX and then fight over uq_live_token. Retrying alone is not enough — a
    burst of simultaneous registrations is a thundering herd and some callers exhaust
    their retries.

    pg_advisory_xact_lock is transaction-scoped, so it releases on the caller's commit
    or rollback with nothing to clean up. The two-argument form takes two int4 keys,
    which (practice_id, day) fits exactly, so distinct practice-days never collide.

    A no-op outside PostgreSQL: SQLite is only used by the single-threaded test suite.
    """
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:practice, :day)"),
        {"practice": practice_id, "day": day.toordinal()},
    )


async def next_walk_in_token(db: AsyncSession, practice: Practice, day: date) -> int:
    """The next walk-in token for one practice-day, in a range bookings cannot reach.

    Scheduled bookings and walk-ins share one token space -- uq_live_token is unique on
    (practice_id, visit_date, token_no) whatever the source -- and a scheduled booking's
    token is its slot's position in the day (slots.py: slot 1 = token 1). Walk-ins
    used to start at a fixed 101 and count only other walk-ins, which is fine until a
    day has more than 100 slots: 5-minute slots from 09:00 to 18:00 is 108, and the
    onboarding form offers 5 minutes. From slot 101 on, the two collided permanently.
    Whichever arrived first won the token, and the other side failed every retry for
    the rest of the day -- a 503 at the desk, or a slot that stayed on offer but could
    never be booked.

    So walk-ins start above the day's last possible slot token as well as above 100,
    and above any token already issued that day by either source, which also covers a
    schedule edited after the first walk-ins of the day.
    """
    rules = list(await db.scalars(select(ScheduleRule).where(ScheduleRule.practice_id == practice.id)))
    slot_tokens = len(day_slots(practice, rules, day))
    last = await db.scalar(
        select(func.max(Appointment.token_no)).where(
            Appointment.practice_id == practice.id,
            Appointment.visit_date == day,
        )
    )
    return max(WALK_IN_TOKEN_START - 1, slot_tokens, last or 0) + 1


async def walk_in_profile(db: AsyncSession, name: str, phone: str | None) -> PatientProfile:
    """The profile for a walk-in, reusing a returning patient's instead of making a new
    one every visit (task P0-20). Without this, a monthly walk-in became twelve
    "patients", inflating visit counts and the doctor's CSV export.

    Two deliberate limits on the match:
      * only profiles with no account (user_id IS NULL). Matching a registered patient's
        profile would attach a stranger's visit to their medical record on a mistyped
        number.
      * name AND phone, not phone alone. One phone number per household is common, so
        phone alone would merge a mother and her child into one patient.
    """
    name = name.strip()
    phone = (phone or "").strip() or None
    if phone:
        existing = await db.scalar(
            select(PatientProfile)
            .where(
                PatientProfile.user_id.is_(None),
                PatientProfile.phone == phone,
                func.lower(PatientProfile.name) == name.lower(),
            )
            .order_by(PatientProfile.id)
            .limit(1)
        )
        if existing:
            return existing
    profile = PatientProfile(name=name, phone=phone, relation="self")
    db.add(profile)
    await db.flush()
    return profile


WALK_IN_TOKEN_RETRIES = 5


def record_lateness(appt: Appointment) -> None:
    """Freeze how late this consult started, at the moment it completes (task P2-04).

    Both timestamps are to hand here, so the subtraction happens once in Python rather
    than on every search in SQL — which also avoids needing datetime arithmetic that
    SQLite and PostgreSQL spell differently.

    Stays NULL for a walk-in: there was no appointment time to be late for, and
    counting walk-ins as punctual would flatter a doctor who only takes them.
    """
    if appt.start_at is None or appt.started_at is None:
        return
    appt.minutes_late = int((appt.started_at - appt.start_at).total_seconds() // 60)


async def create_walk_in(
    db: AsyncSession,
    practice: Practice,
    profile: PatientProfile,
    *,
    code: str,
    reason: str = "",
    booked_by_user_id: int | None = None,
) -> Appointment:
    """Add a walk-in to today's line.

    Token allocation retries on collision (task P0-25). It runs inside a SAVEPOINT
    rather than retrying over a plain rollback, because the caller may already have
    pending work in this transaction — a new patient profile, for one — and a full
    rollback would silently discard it.

    The appointment is flushed but NOT committed: the caller owns the transaction.
    """
    now = now_local()
    # Serialise the read-modify-write for this practice-day before reading MAX.
    await lock_token_allocation(db, practice.id, now.date())
    last_error: IntegrityError | None = None
    for _ in range(WALK_IN_TOKEN_RETRIES):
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
            token_no=await next_walk_in_token(db, practice, now.date()),
            fee=practice.fee,
            reason=reason.strip(),
            checked_in_at=now,
        )
        try:
            async with db.begin_nested():
                db.add(appt)
                await db.flush()
            return appt
        except IntegrityError as e:
            # Someone took this token first. Re-read MAX and try the next one.
            # The savepoint rollback has already detached `appt` from the session, so
            # there is nothing to clean up here — calling db.expunge() would itself
            # raise InvalidRequestError and turn a retryable collision into a 500.
            last_error = e
    raise HTTPException(
        503, "The desk is busy registering walk-ins. Please try again in a moment."
    ) from last_error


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
    if not features.enabled("waitlist"):
        return 0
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
        await notify(
            db,
            e.user_id,
            "slot_open",
            f"A slot just opened with {doctor_name}",
            f"{when}. First to book gets it.",
            link,
        )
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
