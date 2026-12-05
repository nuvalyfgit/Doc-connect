import csv
import io
from datetime import date, timedelta
from itertools import pairwise
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from app.deps import DB, CurrentDoctor
from app.loaders import APPT_OPTS
from app.models import (
    ACTIVE_STATUSES,
    Appointment,
    AppointmentStatus,
    ConsultMode,
    PatientProfile,
    Practice,
    Prescription,
    PrescriptionVersion,
    QueueSession,
    ScheduleBlock,
    ScheduleRule,
)
from app.routers.patient import new_code
from app.schemas import AnnounceIn, BlockIn, DoctorUpdateIn, PrescriptionIn, ScheduleIn, StatusIn, WalkInIn
from app.serializers import (
    appointment_out,
    doctor_out,
    iso,
    practice_out,
    prescription_out,
    queue_out,
    rx_fields,
)
from app.services import consent, features, platform_settings, video
from app.services.audit import audit
from app.services.booking import (
    create_walk_in,
    offer_freed_slot,
    record_lateness,
    walk_in_profile,
)
from app.services.clock import now_local, today_local
from app.services.doctor_stats import stats_for
from app.services.notify import notify, visit_completed
from app.services.outbox import emit
from app.services.queue import NO_SHOW_GRACE, UNDO_WINDOW, WAITING, _order_key, queue_state
from app.services.ratelimit import limit

router = APIRouter(prefix="/api/doctor", tags=["doctor"])


class PracticeRef(BaseModel):
    practice_id: int


class CallNextIn(BaseModel):
    practice_id: int
    # Call this patient instead of the first who has arrived (e.g. nobody is here yet).
    appointment_id: int | None = None


class VideoPracticeIn(BaseModel):
    fee: int
    slot_minutes: int = 15
    # The doctor ticks the telemedicine terms on the Video page (product review 3.8).
    accept_terms: bool = False


async def _practices(db, doctor_id: int) -> list[Practice]:
    return list(
        await db.scalars(
            select(Practice)
            .where(Practice.doctor_id == doctor_id)
            .options(selectinload(Practice.clinic), selectinload(Practice.rules))
            .order_by(Practice.id)
        )
    )


async def _own_practice(db, doctor_id: int, practice_id: int) -> Practice:
    p = await db.scalar(
        select(Practice)
        .where(Practice.id == practice_id, Practice.doctor_id == doctor_id)
        .options(selectinload(Practice.clinic), selectinload(Practice.rules))
        .execution_options(populate_existing=True)
    )
    if not p:
        raise HTTPException(404, "Practice not found")
    return p


async def _own_appointment(db, doctor_id: int, appointment_id: int) -> Appointment:
    a = await db.scalar(
        select(Appointment)
        .where(Appointment.id == appointment_id, Appointment.doctor_id == doctor_id)
        .options(*APPT_OPTS)
        .execution_options(populate_existing=True)
    )
    if not a:
        raise HTTPException(404, "Appointment not found")
    return a


def _rules_out(p: Practice) -> list[dict]:
    return [
        {
            "weekday": r.weekday,
            "start_time": r.start_time.strftime("%H:%M"),
            "end_time": r.end_time.strftime("%H:%M"),
        }
        for r in sorted(p.rules, key=lambda r: (r.weekday, r.start_time))
    ]


@router.get("/me")
async def me(doctor: CurrentDoctor, db: DB):
    stats = (await stats_for(db, [doctor.id]))[doctor.id]
    practices = await _practices(db, doctor.id)
    return {
        **doctor_out(doctor, stats),
        "email": doctor.user.email,
        "commission_pct": await platform_settings.get_int(db, "marketplace_commission_pct"),
        "practices": [{**practice_out(p), "rules": _rules_out(p)} for p in practices],
    }


@router.patch("/me")
async def update_me(body: DoctorUpdateIn, doctor: CurrentDoctor, db: DB):
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(doctor, k, v)
    await db.commit()
    return await me(doctor, db)


@router.get("/video")
async def video_status(doctor: CurrentDoctor, db: DB):
    """What the Video page needs (product review 3.8): whether video is switched on for
    the platform, whether this doctor has accepted the telemedicine terms, and their
    video practice if any."""
    practice = next((p for p in await _practices(db, doctor.id) if p.mode == ConsultMode.video), None)
    return {
        "available": features.enabled("video_consults"),
        "terms_accepted": await consent.has(db, doctor.user_id, "doctor_telemedicine"),
        "practice": {"id": practice.id, "fee": practice.fee, "is_active": practice.is_active}
        if practice
        else None,
        "verified": doctor.verification_status.value == "verified",
    }


@router.post("/practices/video", status_code=201)
async def add_video_practice(body: VideoPracticeIn, doctor: CurrentDoctor, db: DB):
    # No point letting a doctor publish video availability patients cannot book.
    features.require("video_consults")
    if any(p.mode == ConsultMode.video for p in await _practices(db, doctor.id)):
        raise HTTPException(409, "You already offer video consults")
    # Product review 3.8: the Telemedicine Practice Guidelines put duties on the doctor
    # (identify the patient, no recording, no Schedule X / NDPS by video). They are
    # accepted explicitly, once, and the acceptance is kept with its terms version.
    if not await consent.has(db, doctor.user_id, "doctor_telemedicine"):
        if not body.accept_terms:
            raise HTTPException(422, "Read and accept the telemedicine terms first")
        await consent.grant(db, doctor.user_id, "doctor_telemedicine")
        await audit(db, doctor.user_id, "doctor.telemedicine_terms", "doctor", doctor.id)
    p = Practice(
        doctor_id=doctor.id, mode=ConsultMode.video, fee=max(0, body.fee), slot_minutes=body.slot_minutes
    )
    db.add(p)
    await db.commit()
    return {"id": p.id}


@router.get("/stats")
async def stats(doctor: CurrentDoctor, db: DB):
    today = today_local()
    month_start = today.replace(day=1)
    s = (await stats_for(db, [doctor.id]))[doctor.id]

    async def count(*where):
        return (
            await db.scalar(
                select(func.count(Appointment.id)).where(Appointment.doctor_id == doctor.id, *where)
            )
            or 0
        )

    earnings = await db.scalar(
        select(func.coalesce(func.sum(Appointment.fee), 0)).where(
            Appointment.doctor_id == doctor.id,
            Appointment.status == AppointmentStatus.completed,
            Appointment.visit_date >= month_start,
        )
    )
    # Task P2-09: this was seven sequential COUNTs, one per day. One GROUP BY instead,
    # then the days are filled in so a quiet day shows as zero rather than vanishing
    # and compressing the chart.
    week_start = today - timedelta(days=6)
    week_rows = (
        await db.execute(
            select(Appointment.visit_date, func.count(Appointment.id))
            .where(
                Appointment.doctor_id == doctor.id,
                Appointment.visit_date >= week_start,
                Appointment.visit_date <= today,
                Appointment.status != AppointmentStatus.cancelled,
            )
            .group_by(Appointment.visit_date)
        )
    ).all()
    # ruff would prefer dict(week_rows); mypy rejects it, because a SQLAlchemy Row
    # behaves like a tuple at runtime but is not typed as one. The two tools disagree
    # and the type checker wins: unpacking is explicit about the shape either way.
    per_day: dict[date, int] = {  # noqa: C416
        visit_date: count for visit_date, count in week_rows
    }
    week = [
        {
            "date": (d := week_start + timedelta(days=i)).isoformat(),
            "count": per_day.get(d, 0),
        }
        for i in range(7)
    ]
    money = await db.execute(
        select(
            Appointment.channel,
            func.count(Appointment.id),
            func.coalesce(func.sum(Appointment.fee), 0),
            func.coalesce(func.sum(Appointment.commission), 0),
        )
        .where(
            Appointment.doctor_id == doctor.id,
            Appointment.status == AppointmentStatus.completed,
            Appointment.visit_date >= month_start,
        )
        .group_by(Appointment.channel)
    )
    by_channel = {ch.value: {"visits": n, "fees": int(f), "commission": int(c)} for ch, n, f, c in money}
    return {
        "by_channel_month": by_channel,
        "month_commission": sum(v["commission"] for v in by_channel.values()),
        "today_total": await count(
            Appointment.visit_date == today, Appointment.status != AppointmentStatus.cancelled
        ),
        "today_done": await count(
            Appointment.visit_date == today, Appointment.status == AppointmentStatus.completed
        ),
        "upcoming": await count(Appointment.visit_date > today, Appointment.status.in_(ACTIVE_STATUSES)),
        "month_earnings": int(earnings or 0),
        "rating": s.rating,
        "review_count": s.review_count,
        "on_time_pct": s.on_time_pct,
        "patients_seen": s.patients_seen,
        "week": week,
    }


# ---------------------------------------------------------------- live queue


async def _queue_changed(practice_id: int, day: date) -> None:
    """Drop the cached public queue after a change (task P2-15).

    Called from every write that alters the line, so the waiting-room TV reflects a
    doctor's action immediately instead of within the cache TTL.
    """
    from app.services import cache

    await cache.invalidate_queue(practice_id, day)


@router.get("/queue")
async def get_queue(doctor: CurrentDoctor, db: DB, practice_id: int | None = None, day: date | None = None):
    practices = [p for p in await _practices(db, doctor.id) if p.is_active]
    if not practices:
        return {"practices": [], "queue": None}
    practice = next((p for p in practices if p.id == practice_id), practices[0])
    q = await queue_state(db, practice, day or today_local())
    return {
        "practices": [practice_out(p) for p in practices],
        "practice": practice_out(practice),
        "queue": queue_out(q),
    }


async def _session(db, practice_id: int, day: date) -> QueueSession:
    s = await db.scalar(
        select(QueueSession).where(QueueSession.practice_id == practice_id, QueueSession.visit_date == day)
    )
    if not s:
        s = QueueSession(practice_id=practice_id, visit_date=day)
        db.add(s)
    return s


def _ensure_open(s: QueueSession) -> None:
    if s.closed_at:
        raise HTTPException(409, "The clinic is closed for today. Only a portal admin can reopen it.")


def _ensure_no_notice(s: QueueSession) -> None:
    if s.paused_until:
        raise HTTPException(
            409, "You've posted a running-late notice. Tap \"I'm back\" to clear it before calling patients."
        )


@router.post("/queue/start")
async def start_session(body: PracticeRef, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, body.practice_id)
    s = await _session(db, p.id, today_local())
    _ensure_open(s)
    if not s.started_at:
        s.started_at = now_local()
    s.ended_at = None
    await db.commit()
    await _queue_changed(p.id, today_local())
    return await get_queue(doctor, db, p.id)


@router.post("/queue/end")
async def end_session(body: PracticeRef, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, body.practice_id)
    s = await _session(db, p.id, today_local())
    s.ended_at = now_local()
    await db.commit()
    await _queue_changed(p.id, today_local())
    return await get_queue(doctor, db, p.id)


@router.post("/queue/next")
async def call_next(body: CallNextIn, doctor: CurrentDoctor, db: DB):
    """Finish whoever is in the room, then call the first patient who has arrived,
    or a patient the doctor picks."""
    p = await _own_practice(db, doctor.id, body.practice_id)
    today = today_local()
    now = now_local()
    s = await _session(db, p.id, today)
    _ensure_open(s)
    _ensure_no_notice(s)
    if not s.started_at:
        s.started_at = now

    appts = list(
        await db.scalars(
            select(Appointment)
            .where(Appointment.practice_id == p.id, Appointment.visit_date == today)
            .options(selectinload(Appointment.patient))
        )
    )
    waiting = sorted((a for a in appts if a.status in WAITING), key=_order_key)
    if body.appointment_id is not None:
        nxt = next((a for a in waiting if a.id == body.appointment_id), None)
        if not nxt:
            raise HTTPException(409, "That patient isn't waiting in today's line any more")
    else:
        nxt = next((a for a in waiting if a.status == AppointmentStatus.checked_in), None)

    for a in appts:
        if a.status == AppointmentStatus.in_consult:
            a.status = AppointmentStatus.completed
            a.completed_at = now
            record_lateness(a)
            await visit_completed(db, a, doctor.user.full_name)
            await video.close_room(a.video_room_id)
            await emit(
                db,
                "appointment.completed",
                a.id,
                {"appointment_id": a.id, "code": a.code, "completed_at": now.isoformat()},
                a.patient.user_id if a.patient else None,
            )
    if nxt:
        nxt.status = AppointmentStatus.in_consult
        nxt.started_at = now
        nxt.checked_in_at = nxt.checked_in_at or now
        nxt.prev_status = None
        nxt.undo_until = None
    await db.commit()
    await _queue_changed(p.id, today)
    res = await get_queue(doctor, db, p.id)
    res["no_one_arrived"] = nxt is None and bool(waiting)
    return res


@router.post("/walk-ins", status_code=201)
async def add_walk_in(body: WalkInIn, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, body.practice_id)
    if p.mode != ConsultMode.in_clinic:
        raise HTTPException(422, "Walk-ins are only for in-clinic practices")
    _ensure_open(await _session(db, p.id, today_local()))
    profile = await walk_in_profile(db, body.name, body.phone)
    await create_walk_in(db, p, profile, code=new_code(), reason=body.reason)
    await db.commit()
    await _queue_changed(p.id, today_local())
    return await get_queue(doctor, db, p.id)


# ---------------------------------------------------------------- appointments


@router.get("/appointments")
async def list_appointments(
    doctor: CurrentDoctor,
    db: DB,
    scope: Literal["today", "upcoming", "past", "all"] = "upcoming",
    status: AppointmentStatus | None = None,
):
    today = today_local()
    stmt = select(Appointment).where(Appointment.doctor_id == doctor.id).options(*APPT_OPTS)
    if scope == "today":
        stmt = stmt.where(Appointment.visit_date == today)
    elif scope == "upcoming":
        stmt = stmt.where(Appointment.visit_date >= today, Appointment.status.in_(ACTIVE_STATUSES))
    elif scope == "past":
        stmt = stmt.where(Appointment.visit_date < today)
    if status:
        stmt = stmt.where(Appointment.status == status)
    asc = scope in ("today", "upcoming")
    order = (
        (Appointment.visit_date.asc(), Appointment.start_at.asc())
        if asc
        else (Appointment.visit_date.desc(), Appointment.start_at.desc())
    )
    rows = await db.scalars(stmt.order_by(*order).limit(300))
    return [appointment_out(a, with_doctor=False) for a in rows]


@router.get("/appointments/{appointment_id}")
async def appointment_detail(appointment_id: int, doctor: CurrentDoctor, db: DB):
    a = await _own_appointment(db, doctor.id, appointment_id)
    await audit(db, doctor.user_id, "visit.view", "appointment", a.id)
    await db.commit()
    history = await db.scalars(
        select(Appointment)
        .where(
            Appointment.doctor_id == doctor.id,
            Appointment.patient_profile_id == a.patient_profile_id,
            Appointment.id != a.id,
            Appointment.status == AppointmentStatus.completed,
        )
        .options(*APPT_OPTS)
        .order_by(Appointment.visit_date.desc())
        .limit(10)
    )
    return {
        **appointment_out(a, with_doctor=False),
        "prescription": prescription_out(a.prescription),
        "history": [
            {**appointment_out(h, with_doctor=False), "prescription": prescription_out(h.prescription)}
            for h in history
        ],
    }


_TRANSITIONS = {
    "check_in": ({AppointmentStatus.confirmed}, AppointmentStatus.checked_in),
    "start": ({AppointmentStatus.confirmed, AppointmentStatus.checked_in}, AppointmentStatus.in_consult),
    "complete": (
        {AppointmentStatus.in_consult, AppointmentStatus.checked_in, AppointmentStatus.confirmed},
        AppointmentStatus.completed,
    ),
    "no_show": ({AppointmentStatus.confirmed, AppointmentStatus.checked_in}, AppointmentStatus.no_show),
    "cancel": ({AppointmentStatus.confirmed, AppointmentStatus.checked_in}, AppointmentStatus.cancelled),
}
# Marks that can be taken back within UNDO_WINDOW.
_UNDOABLE = {AppointmentStatus.checked_in, AppointmentStatus.no_show}


@router.post("/appointments/{appointment_id}/status")
async def change_status(appointment_id: int, body: StatusIn, doctor: CurrentDoctor, db: DB):
    a = await _own_appointment(db, doctor.id, appointment_id)
    now = now_local()
    if body.action == "undo":
        if a.status not in _UNDOABLE or not a.prev_status or not a.undo_until or a.undo_until < now:
            mins = int(UNDO_WINDOW.total_seconds() // 60)
            raise HTTPException(409, f"This can only be undone within {mins} minutes of marking it")
        if a.status == AppointmentStatus.checked_in:
            a.checked_in_at = None
        a.status = AppointmentStatus(a.prev_status)
        a.prev_status = None
        a.undo_until = None
        await db.commit()
        return appointment_out(await _own_appointment(db, doctor.id, a.id), with_doctor=False)

    allowed, target = _TRANSITIONS[body.action]
    if a.status not in allowed:
        raise HTTPException(
            409,
            f"Can't {body.action.replace('_', ' ')} an appointment that is {a.status.value.replace('_', ' ')}",
        )
    session = await db.scalar(
        select(QueueSession).where(
            QueueSession.practice_id == a.practice_id, QueueSession.visit_date == a.visit_date
        )
    )
    if target == AppointmentStatus.no_show:
        if a.visit_date != today_local() or not (session and session.started_at):
            raise HTTPException(409, "You can mark a no-show once today's session has started")
        if a.start_at and now < a.start_at + NO_SHOW_GRACE:
            when = (a.start_at + NO_SHOW_GRACE).strftime("%I:%M %p").lstrip("0")
            raise HTTPException(409, f"Give them a few more minutes. You can mark a no-show from {when}.")
    if target == AppointmentStatus.checked_in and a.visit_date != today_local():
        raise HTTPException(409, "Patients can only be marked arrived on the day of their visit")
    if target in _UNDOABLE:
        a.prev_status = a.status.value
        a.undo_until = now + UNDO_WINDOW
    if target == AppointmentStatus.in_consult:
        if session:
            _ensure_open(session)
            _ensure_no_notice(session)
        busy = await db.scalar(
            select(Appointment.id).where(
                Appointment.practice_id == a.practice_id,
                Appointment.visit_date == a.visit_date,
                Appointment.status == AppointmentStatus.in_consult,
            )
        )
        if busy:
            raise HTTPException(409, "Finish the current patient first")
        a.started_at = now
        a.checked_in_at = a.checked_in_at or now
    if target == AppointmentStatus.checked_in:
        a.checked_in_at = now
    if target == AppointmentStatus.completed:
        a.started_at = a.started_at or now
        a.completed_at = now
        record_lateness(a)
        await visit_completed(db, a, doctor.user.full_name)
        await video.close_room(a.video_room_id)
    if target == AppointmentStatus.cancelled:
        a.cancelled_at = now
        a.cancel_reason = "Cancelled by doctor"
    a.status = target
    if target == AppointmentStatus.cancelled:
        await db.flush()
        await notify(
            db,
            a.patient.user_id,
            "cancelled",
            f"{doctor.user.full_name} cancelled your visit",
            "Sorry about that. Tap to pick another time.",
            f"/doctors/{doctor.id}",
        )
        await offer_freed_slot(db, a, doctor.user.full_name)
    await audit(db, doctor.user_id, f"visit.{body.action}", "appointment", a.id, {"to": target.value})
    if target in (AppointmentStatus.completed, AppointmentStatus.cancelled, AppointmentStatus.no_show):
        await emit(
            db,
            f"appointment.{target.value}",
            a.id,
            {"appointment_id": a.id, "code": a.code, "status": target.value},
            a.patient.user_id if a.patient else None,
        )
    await db.commit()
    await _queue_changed(a.practice_id, a.visit_date)
    return appointment_out(await _own_appointment(db, doctor.id, a.id), with_doctor=False)


@router.put("/appointments/{appointment_id}/prescription")
async def save_prescription(appointment_id: int, body: PrescriptionIn, doctor: CurrentDoctor, db: DB):
    a = await _own_appointment(db, doctor.id, appointment_id)
    if a.status in (AppointmentStatus.cancelled, AppointmentStatus.no_show):
        raise HTTPException(409, "No prescription for a cancelled visit")
    data = body.model_dump()
    # A save that doesn't mention vitals (an older open tab) leaves them as they are.
    if "vitals" in body.model_fields_set:
        data["vitals"] = body.vitals.model_dump(exclude_none=True) if body.vitals else {}
    else:
        data.pop("vitals")
    data["medicines"] = [m for m in data["medicines"] if m["name"].strip()]
    data["tests"] = [t.strip() for t in data["tests"] if t.strip()]
    rx = a.prescription
    if rx:
        before = rx_fields(rx)
        for k, v in data.items():
            setattr(rx, k, v)
        # Any change to a shared prescription makes a new draft; the patient keeps the shared copy.
        if rx.status == "final" and rx_fields(rx) != before:
            rx.status = "draft"
        rx.updated_at = now_local()
    else:
        db.add(Prescription(appointment_id=a.id, status="draft", version=0, **data))
    await audit(db, doctor.user_id, "prescription.save", "appointment", a.id)
    await db.commit()
    a = await _own_appointment(db, doctor.id, appointment_id)
    return prescription_out(a.prescription)


@router.post("/appointments/{appointment_id}/prescription/share")
async def share_prescription(appointment_id: int, doctor: CurrentDoctor, db: DB):
    """Save and share: freeze this version and tell the patient."""
    a = await _own_appointment(db, doctor.id, appointment_id)
    rx = a.prescription
    if not rx:
        raise HTTPException(409, "Write the prescription first")
    if not rx.diagnosis.strip() and not rx.medicines and not rx.advice.strip() and not rx.tests:
        raise HTTPException(422, "Add a diagnosis, medicines, tests or advice before sharing")
    if rx.status == "final":
        return prescription_out(rx)
    now = now_local()
    rx.version = (rx.version or 0) + 1
    rx.status = "final"
    rx.finalized_at = now
    db.add(PrescriptionVersion(prescription_id=rx.id, version=rx.version, data=rx_fields(rx)))
    await audit(db, doctor.user_id, "prescription.share", "appointment", a.id, {"version": rx.version})
    await emit(
        db,
        "prescription.shared",
        a.id,
        {"appointment_id": a.id, "version": rx.version, **rx_fields(rx)},
        a.patient.user_id,
    )
    first = rx.version == 1
    await notify(
        db,
        a.patient.user_id,
        "prescription",
        f"{'Your prescription' if first else 'An updated prescription'} from {doctor.user.full_name}",
        "Open it any time from your visit. You can print or save it as a PDF.",
        f"/appointments/{a.id}",
    )
    await db.commit()
    a = await _own_appointment(db, doctor.id, appointment_id)
    return prescription_out(a.prescription)


# ---------------------------------------------------------------- schedule


@router.get("/practices/{practice_id}/schedule")
async def get_schedule(practice_id: int, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, practice_id)
    blocks = await db.scalars(
        select(ScheduleBlock)
        .where(ScheduleBlock.practice_id == p.id, ScheduleBlock.end_at >= now_local())
        .order_by(ScheduleBlock.start_at)
    )
    return {
        "practice": practice_out(p),
        "rules": _rules_out(p),
        "blocks": [
            {"id": b.id, "start_at": iso(b.start_at), "end_at": iso(b.end_at), "reason": b.reason}
            for b in blocks
        ],
    }


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


async def _refuse_clash_elsewhere(db, doctor_id: int, practice_id: int, rules) -> None:
    """A doctor can't be at two facilities at once (product review 3.9). The check
    above covers one facility; this one compares with the doctor's sessions at their
    other facilities and names the clash so it can be fixed.

    Video hours are left out: the demo schedules run video alongside clinic hours, and
    whether a doctor may take calls between clinic patients is part of the video work
    (review 3.8). Video is switched off in production until then."""
    others = list(
        await db.scalars(
            select(Practice)
            .where(
                Practice.doctor_id == doctor_id,
                Practice.id != practice_id,
                Practice.mode != ConsultMode.video,
            )
            .options(selectinload(Practice.rules), selectinload(Practice.clinic))
        )
    )
    for r in rules:
        for o in others:
            for x in o.rules:
                if x.weekday == r.weekday and r.start_time < x.end_time and x.start_time < r.end_time:
                    where = o.clinic.name if o.clinic else "another facility"
                    day = WEEKDAYS[r.weekday]
                    raise HTTPException(
                        422,
                        f"{day} {r.start_time:%H:%M} to {r.end_time:%H:%M} overlaps your session at {where} "
                        f"({day} {x.start_time:%H:%M} to {x.end_time:%H:%M}). Change one of them.",
                    )


@router.put("/practices/{practice_id}/schedule")
async def put_schedule(practice_id: int, body: ScheduleIn, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, practice_id)
    if body.slot_minutes and body.slot_minutes not in (5, 10, 15, 20, 30):
        raise HTTPException(422, "Slot length must be 5, 10, 15, 20 or 30 minutes")
    by_day: dict[int, list] = {}
    for r in body.rules:
        by_day.setdefault(r.weekday, []).append(r)
    for rules in by_day.values():
        rules.sort(key=lambda r: r.start_time)
        for a, b in pairwise(rules):
            if b.start_time < a.end_time:
                raise HTTPException(422, "Two sessions on the same day overlap")
    if p.mode != ConsultMode.video:
        await _refuse_clash_elsewhere(db, doctor.id, p.id, body.rules)
    await db.execute(delete(ScheduleRule).where(ScheduleRule.practice_id == p.id))
    for r in body.rules:
        db.add(
            ScheduleRule(practice_id=p.id, weekday=r.weekday, start_time=r.start_time, end_time=r.end_time)
        )
    if body.slot_minutes:
        p.slot_minutes = body.slot_minutes
    if body.fee is not None:
        p.fee = body.fee
    await db.commit()
    return await get_schedule(practice_id, doctor, db)


@router.post("/practices/{practice_id}/blocks", status_code=201)
async def add_block(practice_id: int, body: BlockIn, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, practice_id)
    start, end = body.start_at.replace(tzinfo=None), body.end_at.replace(tzinfo=None)
    if end <= start:
        raise HTTPException(422, "Leave must end after it starts")
    db.add(ScheduleBlock(practice_id=p.id, start_at=start, end_at=end, reason=body.reason))
    await db.commit()
    return await get_schedule(practice_id, doctor, db)


@router.delete("/practices/{practice_id}/blocks/{block_id}")
async def remove_block(practice_id: int, block_id: int, doctor: CurrentDoctor, db: DB):
    p = await _own_practice(db, doctor.id, practice_id)
    await db.execute(
        delete(ScheduleBlock).where(ScheduleBlock.id == block_id, ScheduleBlock.practice_id == p.id)
    )
    await db.commit()
    return await get_schedule(practice_id, doctor, db)


# ---------------------------------------------------------------- broadcast to the line


@router.post("/queue/announce")
async def announce(body: AnnounceIn, doctor: CurrentDoctor, db: DB):
    """'Running 30 min late' or 'Clinic closed today'. Every patient in today's line is told."""
    p = await _own_practice(db, doctor.id, body.practice_id)
    today, now = today_local(), now_local()
    s = await _session(db, p.id, today)
    name = doctor.user.full_name
    msg = body.message.strip()

    if s.closed_at:
        raise HTTPException(409, "The clinic is already closed for today")

    if body.kind == "clear":
        was_late = s.paused_until is not None
        s.paused_until = None
        s.notice = None
        if was_late:
            await db.flush()
            q = await queue_state(db, p, today)
            for e in q.waiting:
                eta = e.eta.strftime("%I:%M %p").lstrip("0")
                await notify(
                    db,
                    e.appointment.patient.user_id,
                    "back",
                    f"{name} is back",
                    f"The queue is moving again. Your expected time is {eta}.",
                    f"/appointments/{e.appointment.id}",
                )
    elif body.kind == "delay":
        if body.minutes < 5:
            raise HTTPException(422, "Pick a delay of at least 5 minutes")
        s.paused_until = now + timedelta(minutes=body.minutes)
        s.notice = msg or f"Running about {body.minutes} min late"
        await db.flush()
        q = await queue_state(db, p, today)
        for e in q.waiting:
            eta = e.eta.strftime("%I:%M %p").lstrip("0")
            await notify(
                db,
                e.appointment.patient.user_id,
                "delay",
                f"{name} is running about {body.minutes} min late",
                f"Your new expected time is {eta}. {msg}".strip(),
                f"/appointments/{e.appointment.id}",
            )
    else:  # closed: a real closure, so make it deliberate
        if len(msg) < 3:
            raise HTTPException(422, "Give a reason. Patients will see it.")
        if body.confirm.strip().upper() != "CLOSE":
            raise HTTPException(422, "Type CLOSE to confirm")
        in_room = await db.scalar(
            select(Appointment.id).where(
                Appointment.practice_id == p.id,
                Appointment.visit_date == today,
                Appointment.status == AppointmentStatus.in_consult,
            )
        )
        if in_room:
            raise HTTPException(
                409, "A patient is with you right now. Finish their consult before closing the day."
            )
        appts = await db.scalars(
            select(Appointment)
            .where(
                Appointment.practice_id == p.id,
                Appointment.visit_date == today,
                Appointment.status.in_(WAITING),
            )
            .options(selectinload(Appointment.patient))
        )
        for a in appts:
            a.status = AppointmentStatus.cancelled
            a.cancelled_at = now
            a.cancel_reason = f"Clinic closed today: {msg}"
            await notify(
                db,
                a.patient.user_id,
                "closed",
                f"{name}'s clinic is closed today",
                (msg + " " if msg else "") + "Your visit is cancelled. Tap to pick a new time.",
                f"/doctors/{doctor.id}",
            )
        await audit(db, doctor.user_id, "day.close", "practice", p.id, {"reason": msg})
        s.closed_at = now
        s.ended_at = now
        s.paused_until = None
        s.notice = msg or "Clinic closed today"
    await db.commit()
    await _queue_changed(p.id, today)
    return await get_queue(doctor, db, p.id)


# ---------------------------------------------------------------- your patients are yours


# Bulk export of patient contact details: deliberately slow to abuse (task P0-29).
@router.get("/patients/export", dependencies=[Depends(limit("patient_export", 5, 3600))])
async def export_patients(doctor: CurrentDoctor, db: DB):
    """Download every patient you've seen. No lock-in."""
    rows = await db.execute(
        select(PatientProfile, func.count(Appointment.id), func.max(Appointment.visit_date))
        .join(Appointment, Appointment.patient_profile_id == PatientProfile.id)
        .where(Appointment.doctor_id == doctor.id, Appointment.status == AppointmentStatus.completed)
        .options(selectinload(PatientProfile.user))
        .group_by(PatientProfile.id)
        .order_by(func.max(Appointment.visit_date).desc())
    )

    # Task P2-13: this built the whole file in memory. A doctor with tens of thousands
    # of patients would have held all of it at once, and the client saw nothing until
    # the last row was formatted. Streamed in chunks instead, so memory is flat and the
    # download starts immediately.
    def rows_as_csv():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["name", "phone", "email", "visits", "last_visit"])
        for prof, n, last in rows:
            w.writerow(
                [
                    prof.name,
                    prof.phone or (prof.user.phone if prof.user else "") or "",
                    prof.user.email if prof.user else "",
                    n,
                    last.isoformat() if last else "",
                ]
            )
            # Hand off roughly every 64 KB rather than per row, which would mean a
            # write syscall per patient.
            if buf.tell() > 65536:
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate(0)
        if buf.tell():
            yield buf.getvalue()

    return StreamingResponse(
        rows_as_csv(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="patients-{doctor.slug or doctor.id}.csv"',
            # This is a list of patients: it must not sit in any shared cache.
            "Cache-Control": "private, no-store",
        },
    )


# ---------------------------------------------------------------- video consult


@router.post("/appointments/{appointment_id}/video/join")
async def doctor_video_join(appointment_id: int, doctor: CurrentDoctor, db: DB):
    """Join the patient's video room. Starts the consult if it hasn't started yet."""
    features.require("video_consults")
    a = await _own_appointment(db, doctor.id, appointment_id)
    if a.mode != ConsultMode.video:
        raise HTTPException(409, "This isn't a video consult")
    if a.status not in (
        AppointmentStatus.confirmed,
        AppointmentStatus.checked_in,
        AppointmentStatus.in_consult,
    ):
        raise HTTPException(409, "This consult isn't active")
    if a.visit_date != today_local():
        raise HTTPException(409, "You can join on the day of the consult")
    now = now_local()
    if a.status != AppointmentStatus.in_consult:
        busy = await db.scalar(
            select(Appointment.id).where(
                Appointment.practice_id == a.practice_id,
                Appointment.visit_date == a.visit_date,
                Appointment.status == AppointmentStatus.in_consult,
                Appointment.id != a.id,
            )
        )
        if busy:
            raise HTTPException(409, "Finish the current patient first")
        session = await _session(db, a.practice_id, a.visit_date)
        _ensure_open(session)
        _ensure_no_notice(session)
        session.started_at = session.started_at or now
        a.status = AppointmentStatus.in_consult
        a.started_at = now
        a.checked_in_at = a.checked_in_at or now
    try:
        a.video_room_id = await video.ensure_room(a.code, a.video_room_id)
        url = await video.join_url(a.video_room_id, "doctor")
    except video.VideoError as e:
        raise HTTPException(503, str(e)) from e
    if not a.doctor_joined_at:
        a.doctor_joined_at = now
        await notify(
            db,
            a.patient.user_id,
            "video",
            f"{doctor.user.full_name} has joined your video consult",
            "Join now from your visit page.",
            f"/appointments/{a.id}",
        )
    await db.commit()
    return {
        "provider": video.provider(),
        "url": url,
        "room_id": a.video_room_id,
        "role": "doctor",
        "patient_waiting": a.patient_joined_at is not None,
    }
