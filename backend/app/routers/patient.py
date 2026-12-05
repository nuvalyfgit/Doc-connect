import secrets
import string
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import and_, not_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.deps import DB, PatientUser
from app.loaders import APPT_OPTS, DOCTOR_OPTS
from app.models import (
    ACTIVE_STATUSES,
    Appointment,
    AppointmentStatus,
    BookingChannel,
    ConsultMode,
    Doctor,
    PatientProfile,
    Practice,
    PrescriptionVersion,
    QueueSession,
    Review,
    User,
    VerificationStatus,
    WaitlistEntry,
    WaitlistStatus,
)
from app.schemas import BookIn, CancelIn, JoinWalkInIn, ProfileIn, ReviewIn, WaitlistIn
from app.serializers import appointment_out, iso, shared_prescription
from app.services import cache, consent, features, video
from app.services.audit import audit
from app.services.booking import close_waitlist_for_booking, commission_for, create_walk_in, offer_freed_slot
from app.services.clock import now_local, today_local
from app.services.notify import inbox, mark_all_read, notify
from app.services.outbox import emit
from app.services.queue import queue_state
from app.services.slots import availability
from app.services.video_rules import LIVE, doctor_no_show, video_state, window

router = APIRouter(prefix="/api/patient", tags=["patient"])

_CODE_CHARS = string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"


def new_code() -> str:
    """A short handle a patient can read out over the phone.

    Six characters from a 32-symbol alphabet (no O or I, which are misread as 0 and 1).
    That is ~1.07 billion codes; the unique constraint on the column is what actually
    guarantees uniqueness, and callers handle the collision.
    """
    return "DC-" + "".join(secrets.choice(_CODE_CHARS) for _ in range(6))


def _is_code_collision(error: IntegrityError) -> bool:
    """Whether this IntegrityError was the appointment code rather than the slot.

    Matched on the message because the constraint name differs by backend
    (`appointments_code_key` on PostgreSQL, `appointments.code` on SQLite). Getting it
    wrong only changes which message the patient sees, so a loose match is acceptable
    where a wrong guess is not harmful.
    """
    text = str(getattr(error, "orig", error)).lower()
    return "code" in text and "uq_live_slot" not in text and "uq_live_token" not in text


def profile_out(p: PatientProfile) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "relation": p.relation,
        "gender": p.gender,
        "date_of_birth": iso(p.date_of_birth),
    }


@router.get("/profiles")
async def list_profiles(user: PatientUser, db: DB):
    rows = await db.scalars(
        select(PatientProfile).where(PatientProfile.user_id == user.id).order_by(PatientProfile.id)
    )
    return [profile_out(p) for p in rows]


@router.post("/profiles", status_code=201)
async def add_profile(body: ProfileIn, user: PatientUser, db: DB):
    if body.relation == "self":
        # Every account already has exactly one "self" profile, made at sign-up.
        raise HTTPException(422, "Pick how they're related to you")
    count = len(list(await db.scalars(select(PatientProfile.id).where(PatientProfile.user_id == user.id))))
    if count >= 8:
        raise HTTPException(422, "You can add up to 8 family members")
    p = PatientProfile(user_id=user.id, **body.model_dump())
    db.add(p)
    await audit(db, user.id, "profile.added", "patient_profile", None, {"relation": body.relation})
    await db.commit()
    return profile_out(p)


async def _own_profile(db, user_id: int, profile_id: int) -> PatientProfile:
    p = await db.scalar(
        select(PatientProfile).where(PatientProfile.id == profile_id, PatientProfile.user_id == user_id)
    )
    if not p:
        raise HTTPException(404, "Family member not found")
    return p


@router.put("/profiles/{profile_id}")
async def update_profile(profile_id: int, body: ProfileIn, user: PatientUser, db: DB):
    """Correct a family member's details (product review 2.7)."""
    p = await _own_profile(db, user.id, profile_id)
    if (p.relation == "self") != (body.relation == "self"):
        raise HTTPException(422, "Your own profile stays yours; add someone else as a new family member")
    p.name = body.name
    p.relation = body.relation
    p.gender = body.gender
    p.date_of_birth = body.date_of_birth
    await audit(db, user.id, "profile.updated", "patient_profile", p.id)
    await db.commit()
    return profile_out(p)


@router.delete("/profiles/{profile_id}", status_code=204)
async def remove_profile(profile_id: int, user: PatientUser, db: DB):
    """Remove a family member who has no visits on record. Visits are medical records
    the clinic must keep, so a member with any is kept too."""
    p = await _own_profile(db, user.id, profile_id)
    if p.relation == "self":
        raise HTTPException(422, "You can't remove yourself")
    if await db.scalar(select(Appointment.id).where(Appointment.patient_profile_id == p.id).limit(1)):
        raise HTTPException(
            409, f"{p.name} has visits on record, which the clinic must keep, so they can't be removed."
        )
    await audit(db, user.id, "profile.removed", "patient_profile", p.id)
    await db.delete(p)
    await db.commit()


async def _own_appointment(db, user_id: int, appointment_id: int) -> Appointment:
    a = await db.scalar(
        select(Appointment)
        .join(PatientProfile, PatientProfile.id == Appointment.patient_profile_id)
        .where(Appointment.id == appointment_id, PatientProfile.user_id == user_id)
        .options(*APPT_OPTS)
        .execution_options(populate_existing=True)
    )
    if not a:
        raise HTTPException(404, "Appointment not found")
    return a


# Between two in-person visits at different places, time to get from one to the other.
TRAVEL_GAP = timedelta(minutes=30)


async def _refuse_overlap(
    db, profile: PatientProfile, practice: Practice, start: datetime, end: datetime
) -> None:
    """One person can't be in two consultations at once (product review 2.11).

    Same person only: a parent may book their child and themselves for the same time.
    Two in-person visits at different places also need TRAVEL_GAP between them; a video
    call needs no travel, so only a real overlap counts there.
    """
    rows = (
        await db.execute(
            select(Appointment, Practice.clinic_id, User.full_name)
            .join(Practice, Practice.id == Appointment.practice_id)
            .join(Doctor, Doctor.id == Appointment.doctor_id)
            .join(User, User.id == Doctor.user_id)
            .where(
                Appointment.patient_profile_id == profile.id,
                Appointment.status.in_(ACTIVE_STATUSES),
                Appointment.start_at < end + TRAVEL_GAP,
                Appointment.end_at > start - TRAVEL_GAP,
            )
        )
    ).all()
    for other, clinic_id, doctor_name in rows:
        travel = (
            practice.mode != ConsultMode.video
            and other.mode != ConsultMode.video
            and clinic_id != practice.clinic_id
        )
        gap = TRAVEL_GAP if travel else timedelta(0)
        if other.start_at < end + gap and other.end_at > start - gap:
            when = other.start_at.strftime("%I:%M %p").lstrip("0")
            who = "You already have" if profile.relation == "self" else f"{profile.name} already has"
            why = (
                ""
                if other.start_at < end and other.end_at > start
                else ", too close to get from one to the other"
            )
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{who} a visit with {doctor_name} at {when} that day{why}. Pick another time.",
            )


@router.post("/appointments", status_code=201)
async def book(body: BookIn, user: PatientUser, db: DB):
    profiles = list(await db.scalars(select(PatientProfile).where(PatientProfile.user_id == user.id)))
    if body.profile_id:
        profile = next((p for p in profiles if p.id == body.profile_id), None)
    else:
        profile = next((p for p in profiles if p.relation == "self"), profiles[0] if profiles else None)
    if not profile:
        raise HTTPException(422, "Choose who the appointment is for")

    practice = await db.get(Practice, body.practice_id)
    if not practice or not practice.is_active:
        raise HTTPException(404, "This doctor isn't taking bookings here")
    doctor = await db.scalar(select(Doctor).where(Doctor.id == practice.doctor_id).options(*DOCTOR_OPTS))
    if not doctor or doctor.verification_status != VerificationStatus.verified:
        raise HTTPException(404, "Doctor not found")

    # Refuse the booking rather than take it and strand the patient. With no video
    # provider configured the call screen is a placeholder, so a "confirmed" video
    # appointment is a consultation that cannot happen -- and nothing about it looks
    # wrong until the patient is sitting in front of a dead link.
    if practice.mode == ConsultMode.video:
        features.require("video_consults")

    start_at = body.start_at.replace(tzinfo=None, second=0, microsecond=0)
    day = start_at.date()
    slots = (await availability(db, [practice], day, 1))[practice.id][day]
    slot = next((s for s in slots if s.start == start_at), None)
    if not slot:
        raise HTTPException(422, "That time isn't in the doctor's schedule")
    if not slot.available:
        raise HTTPException(status.HTTP_409_CONFLICT, "That slot was just taken. Pick another one.")

    clash = await db.scalar(
        select(Appointment.id).where(
            Appointment.patient_profile_id == profile.id,
            Appointment.doctor_id == doctor.id,
            Appointment.visit_date == day,
            Appointment.status.in_(ACTIVE_STATUSES),
        )
    )
    if clash:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"{profile.name} already has a booking with this doctor that day"
        )

    await _refuse_overlap(db, profile, practice, slot.start, slot.end)

    channel = BookingChannel(body.via)
    appt = Appointment(
        code=new_code(),
        practice_id=practice.id,
        doctor_id=doctor.id,
        patient_profile_id=profile.id,
        booked_by_user_id=user.id,
        mode=practice.mode,
        channel=channel,
        commission=await commission_for(db, practice.fee, channel),
        visit_date=day,
        start_at=slot.start,
        end_at=slot.end,
        token_no=slot.token,
        fee=practice.fee,
        reason=body.reason.strip(),
    )
    db.add(appt)
    await close_waitlist_for_booking(db, practice.id, profile.id, day)
    when = slot.start.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
    # `code` is a random 6-character handle with a unique constraint, so a collision is
    # possible — about one booking in 400,000 at a million bookings. It used to surface
    # as "that slot was just taken", which sends the patient to pick another time when
    # nothing was wrong with this one. A fresh code and one retry is the fix.
    try:
        # The event and the notification are written in the SAME transaction as the
        # booking, which is the whole point of the outbox: an event exists if and only
        # if the booking was saved (see services/outbox.py). Committing first and
        # emitting afterwards meant a crash in between left a confirmed booking with no
        # event and no notification to the doctor (task P0-19).
        # flush() assigns appt.id, and is also where uq_live_slot fires on a race.
        await db.flush()
        await emit(
            db,
            "appointment.booked",
            appt.id,
            {
                "appointment_id": appt.id,
                "code": appt.code,
                "doctor_id": doctor.id,
                "patient_profile_id": profile.id,
                "start_at": slot.start.isoformat(),
                "mode": appt.mode.value,
            },
            user.id,
        )
        await notify(
            db,
            doctor.user_id,
            "booking",
            f"New booking: {profile.name}",
            f"{when} · token {slot.token}{' · ' + appt.reason if appt.reason else ''}",
            f"/doctor/appointments/{appt.id}",
        )
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _is_code_collision(e):
            # Nothing is wrong with the slot; the handle just clashed. Say nothing to
            # the patient and let them retry, rather than blaming the slot.
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Something went wrong saving that booking. Please try again."
            ) from None
        raise HTTPException(status.HTTP_409_CONFLICT, "That slot was just taken. Pick another one.") from None
    return appointment_out(await _own_appointment(db, user.id, appt.id))


@router.get("/appointments")
async def my_appointments(
    user: PatientUser,
    db: DB,
    scope: Literal["all", "upcoming", "past"] = "all",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
):
    """The family's visits. `upcoming` is every active visit from today on, soonest
    first; `past` is everything else, newest first, `limit` at a time. Product review
    2.4: the visits page used to load the whole history on every sign-in (152 visits,
    120 KB for the demo account) to show the few upcoming ones. No scope still returns
    everything, for older clients."""
    stmt = (
        select(Appointment)
        .join(PatientProfile, PatientProfile.id == Appointment.patient_profile_id)
        .where(PatientProfile.user_id == user.id)
        .options(*APPT_OPTS)
    )
    upcoming = and_(Appointment.status.in_(ACTIVE_STATUSES), Appointment.visit_date >= today_local())
    if scope == "upcoming":
        stmt = stmt.where(upcoming).order_by(Appointment.visit_date, Appointment.start_at, Appointment.id)
    else:
        if scope == "past":
            stmt = stmt.where(not_(upcoming))
        stmt = stmt.order_by(
            Appointment.visit_date.desc(), Appointment.start_at.desc(), Appointment.id.desc()
        )
        if scope == "past":
            stmt = stmt.offset(offset).limit(limit)
    return [appointment_out(a) for a in await db.scalars(stmt)]


@router.get("/appointments/{appointment_id}")
async def appointment_detail(appointment_id: int, user: PatientUser, db: DB):
    a = await _own_appointment(db, user.id, appointment_id)
    out = appointment_out(a)
    last = None
    if a.prescription and a.prescription.status != "final" and a.prescription.version:
        last = await db.scalar(
            select(PrescriptionVersion.data).where(
                PrescriptionVersion.prescription_id == a.prescription.id,
                PrescriptionVersion.version == a.prescription.version,
            )
        )
    out["prescription"] = shared_prescription(a.prescription, last)
    out["video"] = video_state(a, now_local())
    await audit(db, user.id, "visit.view", "appointment", a.id)
    await db.commit()
    out["live"] = None
    out["can_check_in"] = False
    if a.status in ACTIVE_STATUSES and a.visit_date >= now_local().date():
        q = await queue_state(db, a.practice, a.visit_date)
        entry = q.entry_for(a.id)
        out["can_check_in"] = (
            a.status == AppointmentStatus.confirmed
            and a.mode == ConsultMode.in_clinic
            and a.visit_date == now_local().date()
        )
        if entry and out["video"]:
            out["video"] = video_state(a, now_local(), entry.eta)
        out["live"] = {
            "notice": q.session.notice if q.session else None,
            "paused_until": iso(q.session.paused_until) if q.session else None,
            "started": bool(q.session and q.session.started_at),
            "delay_minutes": q.delay_minutes,
            "avg_consult_minutes": q.avg_consult_minutes,
            "now_serving_token": q.now_serving.token_no if q.now_serving else None,
            "people_ahead": entry.position if entry else 0,
            "eta": iso(entry.eta) if entry else None,
            "in_consult": a.status == AppointmentStatus.in_consult,
            "queue_length": len(q.waiting),
        }
    return out


@router.post("/appointments/{appointment_id}/cancel")
async def cancel(appointment_id: int, body: CancelIn, user: PatientUser, db: DB):
    a = await _own_appointment(db, user.id, appointment_id)
    no_show = doctor_no_show(a, now_local())  # video: the doctor never joined
    if not no_show:
        if a.status != AppointmentStatus.confirmed:
            raise HTTPException(409, "Only upcoming appointments can be cancelled")
        if a.start_at and a.start_at <= now_local():
            raise HTTPException(409, "This appointment has already started")
    if no_show:
        body.reason = "Doctor didn't join the video consult"
    a.status = AppointmentStatus.cancelled
    a.cancelled_at = now_local()
    a.cancel_reason = body.reason or "Cancelled by patient"
    await db.flush()
    await offer_freed_slot(db, a, a.doctor.user.full_name)
    await audit(db, user.id, "visit.cancel", "appointment", a.id, {"reason": a.cancel_reason})
    await emit(
        db,
        "appointment.cancelled",
        a.id,
        {"appointment_id": a.id, "code": a.code, "reason": a.cancel_reason},
        user.id,
    )
    when = (
        a.start_at.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
        if a.start_at
        else a.visit_date.isoformat()
    )
    await notify(
        db,
        a.doctor.user_id,
        "cancelled",
        f"{a.patient.name} cancelled",
        f"Their {when} visit. The slot is open again.",
        f"/doctor/appointments/{a.id}",
    )
    await db.commit()
    return appointment_out(await _own_appointment(db, user.id, a.id))


@router.post("/appointments/{appointment_id}/review", status_code=201)
async def review(appointment_id: int, body: ReviewIn, user: PatientUser, db: DB):
    a = await _own_appointment(db, user.id, appointment_id)
    if a.status != AppointmentStatus.completed:
        raise HTTPException(409, "You can review a visit once it's completed")
    if a.review:
        raise HTTPException(409, "You've already reviewed this visit")
    db.add(
        Review(appointment_id=a.id, doctor_id=a.doctor_id, rating=body.rating, comment=body.comment.strip())
    )
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- at the clinic (QR)


async def _profile_for(db, user_id: int, profile_id: int | None) -> PatientProfile:
    profiles = list(await db.scalars(select(PatientProfile).where(PatientProfile.user_id == user_id)))
    p = (
        next((x for x in profiles if x.id == profile_id), None)
        if profile_id
        else next((x for x in profiles if x.relation == "self"), profiles[0] if profiles else None)
    )
    if not p:
        raise HTTPException(422, "Choose who this is for")
    return p


async def _today_session(db, practice_id: int) -> QueueSession | None:
    return await db.scalar(
        select(QueueSession).where(
            QueueSession.practice_id == practice_id, QueueSession.visit_date == today_local()
        )
    )


@router.post("/appointments/{appointment_id}/check-in")
async def check_in(appointment_id: int, user: PatientUser, db: DB):
    """Patient scanned the QR at the clinic door: 'I'm here'."""
    a = await _own_appointment(db, user.id, appointment_id)
    if a.mode != ConsultMode.in_clinic or a.visit_date != today_local():
        raise HTTPException(409, "You can check in at the clinic on the day of your visit")
    if a.status != AppointmentStatus.confirmed:
        raise HTTPException(
            409, "You're already checked in" if a.status in ACTIVE_STATUSES else "This booking isn't active"
        )
    s = await _today_session(db, a.practice_id)
    if s and s.closed_at:
        raise HTTPException(409, "The clinic is closed today")
    a.status = AppointmentStatus.checked_in
    a.checked_in_at = now_local()
    await notify(
        db,
        a.doctor.user_id,
        "arrived",
        f"{a.patient.name} has arrived",
        f"Token {a.token_no} is waiting.",
        "/doctor",
    )
    await db.commit()
    # The waiting-room TV shows this patient as here, so drop its cached copy
    # rather than letting it lag behind (task P2-15).
    await cache.invalidate_queue(a.practice_id, a.visit_date)
    return appointment_out(await _own_appointment(db, user.id, a.id))


@router.post("/walk-in", status_code=201)
async def join_as_walk_in(body: JoinWalkInIn, user: PatientUser, db: DB):
    """No booking? Scan the clinic QR and join the same line as everyone else."""
    practice = await db.get(Practice, body.practice_id)
    if not practice or not practice.is_active or practice.mode != ConsultMode.in_clinic:
        raise HTTPException(404, "This clinic isn't taking walk-ins here")
    s = await _today_session(db, practice.id)
    if not s or not s.started_at or s.ended_at or s.closed_at:
        raise HTTPException(409, "The doctor hasn't opened today's queue yet. Please ask at the desk.")
    profile = await _profile_for(db, user.id, body.profile_id)
    clash = await db.scalar(
        select(Appointment.id).where(
            Appointment.patient_profile_id == profile.id,
            Appointment.doctor_id == practice.doctor_id,
            Appointment.visit_date == today_local(),
            Appointment.status.in_(ACTIVE_STATUSES),
        )
    )
    if clash:
        raise HTTPException(409, f"{profile.name} is already in today's line. Open your visit to check in.")
    appt = await create_walk_in(
        db, practice, profile, code=new_code(), reason=body.reason, booked_by_user_id=user.id
    )
    await db.commit()
    await cache.invalidate_queue(practice.id, appt.visit_date)  # task P2-15
    return appointment_out(await _own_appointment(db, user.id, appt.id))


# ---------------------------------------------------------------- waitlist


def _waitlist_out(e: WaitlistEntry) -> dict:
    return {
        "id": e.id,
        "practice_id": e.practice_id,
        "doctor_id": e.practice.doctor_id,
        "doctor_name": e.practice.doctor.user.full_name,
        "mode": e.practice.mode.value,
        "latest_date": iso(e.latest_date),
        "profile": {"id": e.profile.id, "name": e.profile.name},
        "status": e.status.value,
        "last_notified_at": iso(e.last_notified_at),
    }


@router.get("/waitlist")
async def my_waitlist(user: PatientUser, db: DB):
    rows = await db.scalars(
        select(WaitlistEntry)
        .where(
            WaitlistEntry.user_id == user.id,
            WaitlistEntry.status == WaitlistStatus.active,
            WaitlistEntry.latest_date >= today_local(),
        )
        .options(
            selectinload(WaitlistEntry.practice).selectinload(Practice.doctor).selectinload(Doctor.user),
            selectinload(WaitlistEntry.profile),
        )
        .order_by(WaitlistEntry.latest_date)
    )
    return [_waitlist_out(e) for e in rows]


@router.post("/waitlist", status_code=201)
async def join_waitlist(body: WaitlistIn, user: PatientUser, db: DB):
    features.require("waitlist")
    practice = await db.get(Practice, body.practice_id)
    if not practice or not practice.is_active:
        raise HTTPException(404, "Practice not found")
    if body.latest_date < today_local():
        raise HTTPException(422, "Pick today or a later date")
    profile = await _profile_for(db, user.id, body.profile_id)
    existing = await db.scalar(
        select(WaitlistEntry).where(
            WaitlistEntry.user_id == user.id,
            WaitlistEntry.practice_id == practice.id,
            WaitlistEntry.profile_id == profile.id,
            WaitlistEntry.status == WaitlistStatus.active,
        )
    )
    if existing:
        existing.latest_date = body.latest_date
    else:
        db.add(
            WaitlistEntry(
                user_id=user.id, profile_id=profile.id, practice_id=practice.id, latest_date=body.latest_date
            )
        )
    await db.commit()
    return {"ok": True}


@router.delete("/waitlist/{entry_id}")
async def leave_waitlist(entry_id: int, user: PatientUser, db: DB):
    e = await db.get(WaitlistEntry, entry_id)
    if not e or e.user_id != user.id:
        raise HTTPException(404, "Not found")
    e.status = WaitlistStatus.removed
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- notifications


@router.get("/notifications")
async def notifications(user: PatientUser, db: DB):
    return await inbox(db, user.id)


@router.post("/notifications/read")
async def mark_read(user: PatientUser, db: DB):
    await mark_all_read(db, user.id)
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- video consult


@router.post("/appointments/{appointment_id}/video/consent")
async def video_consent(appointment_id: int, user: PatientUser, db: DB):
    """Telemedicine consent (Telemedicine Practice Guidelines 2020), once per consult."""
    features.require("video_consults")
    a = await _own_appointment(db, user.id, appointment_id)
    if a.mode != ConsultMode.video:
        raise HTTPException(409, "This isn't a video consult")
    a.video_consent_at = a.video_consent_at or now_local()
    await consent.grant(db, user.id, "telemedicine")
    await db.commit()
    return {"ok": True}


@router.post("/appointments/{appointment_id}/video/join")
async def video_join(appointment_id: int, user: PatientUser, db: DB):
    """Enter the video room. Also counts as checking in, so the doctor sees you're waiting.
    Call again to rejoin after a dropped call."""
    features.require("video_consults")
    a = await _own_appointment(db, user.id, appointment_id)
    now = now_local()
    if a.mode != ConsultMode.video:
        raise HTTPException(409, "This isn't a video consult")
    if a.status not in LIVE:
        raise HTTPException(409, "This consult isn't active any more")
    if not a.video_consent_at:
        raise HTTPException(409, "Please accept the video consult consent first")
    opens, closes = window(a)
    if now < opens:
        raise HTTPException(
            409, f"The room opens at {opens.strftime('%I:%M %p').lstrip('0')}, 10 minutes before your time"
        )
    if now > closes:
        raise HTTPException(409, "This consult's time has passed")
    try:
        a.video_room_id = await video.ensure_room(a.code, a.video_room_id)
        url = await video.join_url(a.video_room_id, "patient")
    except video.VideoError as e:
        raise HTTPException(503, str(e)) from e
    first = a.patient_joined_at is None
    a.patient_joined_at = a.patient_joined_at or now
    if a.status == AppointmentStatus.confirmed:
        a.status = AppointmentStatus.checked_in
        a.checked_in_at = now
    if first:
        await notify(
            db,
            a.doctor.user_id,
            "arrived",
            f"{a.patient.name} is in the video waiting room",
            f"Token {a.token_no}. Call them when it's their turn.",
            "/doctor",
        )
    await db.commit()
    return {"provider": video.provider(), "url": url, "room_id": a.video_room_id, "role": "patient"}


# ---------------------------------------------------------------- consents


@router.get("/consents")
async def my_consents(user: PatientUser, db: DB):
    return {p: await consent.has(db, user.id, p) for p in ("care", "notifications", "emr_sync")}


@router.put("/consents")
async def set_consents(body: dict, user: PatientUser, db: DB):
    """Only EMR sharing is optional; care and notifications come with the account."""
    if "emr_sync" in body:
        if body["emr_sync"]:
            await consent.grant(db, user.id, "emr_sync")
        else:
            await consent.revoke(db, user.id, "emr_sync")
        await audit(db, user.id, "consent.emr_sync", "user", user.id, {"granted": bool(body["emr_sync"])})
    await db.commit()
    return await my_consents(user, db)
