"""Admin / clinic dashboard.

super_admin  sees and manages everything.
clinic_admin sees only their own clinic: its doctors, bookings and patients.
"""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.deps import DB, AdminUser
from app.loaders import APPT_OPTS, DOCTOR_OPTS
from app.models import (
    Appointment,
    AppointmentStatus,
    Clinic,
    ConsultMode,
    Doctor,
    PatientProfile,
    QueueSession,
    Practice,
    Role,
    User,
    VerificationStatus,
    DoctorDocument,
    Workplace,
    WorkplaceStatus,
)
from app.schemas import ClinicIn, PracticeCreateIn, VerifyIn
from app.serializers import appointment_out, clinic_out, doctor_out, iso, practice_out, user_out
from app.services.clock import now_local, today_local
from app.routers.onboarding import workplace_out
from pydantic import BaseModel, Field
from app.services import registry
from app.services.doctor_stats import stats_for
from app.services.notify import notify
from app.services.audit import audit

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _is_super(u: User) -> bool:
    return u.role == Role.super_admin


def _require_super(u: User) -> None:
    if not _is_super(u):
        raise HTTPException(403, "Only platform admins can do this")


def _clinic_doctor_ids(clinic_id: int):
    return select(Practice.doctor_id).where(Practice.clinic_id == clinic_id)


def _scope_appointments(stmt, u: User):
    if _is_super(u):
        return stmt
    return stmt.join(Practice, Practice.id == Appointment.practice_id).where(Practice.clinic_id == u.clinic_id)


@router.get("/me")
async def admin_me(user: AdminUser, db: DB):
    clinic = await db.get(Clinic, user.clinic_id) if user.clinic_id else None
    return {"user": user_out(user), "clinic": clinic_out(clinic), "is_super": _is_super(user)}


@router.get("/overview")
async def overview(user: AdminUser, db: DB):
    today = today_local()

    async def appt_count(*where):
        stmt = _scope_appointments(select(func.count(Appointment.id)), user).where(*where)
        return await db.scalar(stmt) or 0

    daily = []
    for i in range(13, -1, -1):
        d = today - timedelta(days=i)
        daily.append(
            {
                "date": d.isoformat(),
                "booked": await appt_count(Appointment.visit_date == d, Appointment.status != AppointmentStatus.cancelled),
                "completed": await appt_count(Appointment.visit_date == d, Appointment.status == AppointmentStatus.completed),
            }
        )

    revenue_stmt = _scope_appointments(select(func.coalesce(func.sum(Appointment.fee), 0)), user).where(
        Appointment.status == AppointmentStatus.completed, Appointment.visit_date >= today - timedelta(days=29)
    )
    doctors_stmt = select(func.count(Doctor.id)).where(Doctor.verification_status == VerificationStatus.verified)
    pending_stmt = select(func.count(Doctor.id)).where(Doctor.verification_status == VerificationStatus.pending)
    if not _is_super(user):
        doctors_stmt = doctors_stmt.where(Doctor.id.in_(_clinic_doctor_ids(user.clinic_id)))
        pending_stmt = pending_stmt.where(Doctor.id.in_(_clinic_doctor_ids(user.clinic_id)))

    total_30 = await appt_count(Appointment.visit_date >= today - timedelta(days=29))
    cancelled_30 = await appt_count(
        Appointment.visit_date >= today - timedelta(days=29),
        Appointment.status.in_((AppointmentStatus.cancelled, AppointmentStatus.no_show)),
    )
    mode_rows = await db.execute(
        _scope_appointments(select(Appointment.mode, func.count(Appointment.id)), user)
        .where(Appointment.visit_date >= today - timedelta(days=29))
        .group_by(Appointment.mode)
    )
    return {
        "today": await appt_count(Appointment.visit_date == today, Appointment.status != AppointmentStatus.cancelled),
        "live_now": await appt_count(Appointment.visit_date == today, Appointment.status == AppointmentStatus.in_consult),
        "waiting_now": await appt_count(
            Appointment.visit_date == today,
            Appointment.status.in_((AppointmentStatus.confirmed, AppointmentStatus.checked_in)),
        ),
        "revenue_30d": int(await db.scalar(revenue_stmt) or 0),
        "doctors": await db.scalar(doctors_stmt) or 0,
        "pending_verification": await db.scalar(pending_stmt) or 0,
        "clinics": await db.scalar(select(func.count(Clinic.id))) if _is_super(user) else 1,
        "patients": await db.scalar(select(func.count(User.id)).where(User.role == Role.patient)) if _is_super(user) else None,
        "drop_rate_30d": round(100 * cancelled_30 / total_30) if total_30 else 0,
        "by_mode_30d": {m.value: n for m, n in mode_rows},
        "daily": daily,
    }


# ---------------------------------------------------------------- doctors


QUEUES = ("review", "needs_docs", "appeals", "recheck", "verified", "rejected", "suspended", "onboarding")


def _queue_of(d: Doctor, wps: list, now) -> set[str]:
    q = set()
    ps = d.profile_status or ("verified" if d.verification_status == VerificationStatus.verified else "draft")
    if ps == "in_review" or (ps in ("verified", "needs_info") and any(w.status == WorkplaceStatus.in_review for w in wps)):
        q.add("review")
    if ps == "needs_info":
        q.add("needs_docs")
    if ps == "rejected" and d.appealed_at and d.appeal_note:
        q.add("appeals")
    if ps == "verified" and (not d.registry_checked_at or d.registry_checked_at < now - timedelta(days=365)):
        q.add("recheck")
    q.add({"draft": "onboarding"}.get(ps, ps))
    return q


@router.get("/doctors")
async def list_doctors(user: AdminUser, db: DB, queue: str = "", q: str = ""):
    from app.services import verification as v
    from app.models import DoctorDocument

    stmt = select(Doctor).join(User, User.id == Doctor.user_id).options(*DOCTOR_OPTS).order_by(Doctor.created_at.desc())
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(User.full_name).like(like), func.lower(Doctor.registration_no).like(like)))
    if not _is_super(user):
        stmt = stmt.where(Doctor.id.in_(_clinic_doctor_ids(user.clinic_id)))
    doctors = list(await db.scalars(stmt))
    ids = [d.id for d in doctors]
    wps: dict[int, list] = {}
    docs: dict[int, list] = {}
    if ids:
        for w in await db.scalars(select(Workplace).where(Workplace.doctor_id.in_(ids))
                                  .options(selectinload(Workplace.clinic), selectinload(Workplace.practice).selectinload(Practice.rules))
                                  .order_by(Workplace.id)):
            wps.setdefault(w.doctor_id, []).append(w)
        for x in await db.scalars(select(DoctorDocument).where(DoctorDocument.doctor_id.in_(ids)).order_by(DoctorDocument.id)):
            docs.setdefault(x.doctor_id, []).append(x)
    now = now_local()
    stats = await stats_for(db, ids)
    out = []
    for d in doctors:
        queues = _queue_of(d, wps.get(d.id, []), now)
        if queue and queue not in queues:
            continue
        sys = v.SYSTEMS.get(d.system_of_medicine or "allopathy")
        upcoming = 0
        if d.profile_status == "suspended":
            upcoming = await db.scalar(select(func.count(Appointment.id)).where(
                Appointment.doctor_id == d.id, Appointment.visit_date >= now.date(),
                Appointment.status.in_((AppointmentStatus.confirmed, AppointmentStatus.checked_in)))) or 0
        out.append({
            **doctor_out(d, stats[d.id]),
            "email": None if d.user.email.endswith(".invalid") else d.user.email,
            "phone": d.user.phone, "is_active": d.user.is_active,
            "applied_at": iso(d.created_at), "submitted_at": iso(d.submitted_at),
            "waiting_hours": int((now - d.submitted_at).total_seconds() // 3600) if d.submitted_at and "review" in queues else None,
            "queues": sorted(queues), "system": d.system_of_medicine, "register": sys["register"], "lookup_url": sys["lookup"],
            "degree": sys["degree"], "registration_year": d.registration_year,
            "profile_status": d.profile_status, "profile_note": d.profile_note,
            "registry_result": d.registry_result, "registry_note": d.registry_note, "registry_checked_at": iso(d.registry_checked_at),
            "digilocker_unavailable": bool(d.digilocker_unavailable), "decided_by": d.decided_by,
            "appeal_note": d.appeal_note, "appealed_at": iso(d.appealed_at), "upcoming_bookings": upcoming,
            "rohini_lookup": v.ROHINI_LOOKUP,
            "documents": [v.doc_out(x) for x in docs.get(d.id, []) if x.workplace_id is None],
            "workplaces": [workplace_out(w, docs.get(d.id, [])) for w in wps.get(d.id, [])],
            "practices": [practice_out(p) for p in d.practices],
        })
    return out


class ProfileAction(BaseModel):
    action: Literal["approve", "request_docs", "reject", "suspend", "reinstate", "recheck_ok"]
    message: str = Field(default="", max_length=400)
    registry_result: Literal["found", "certificate", "not_found"] | None = None
    registry_note: str = Field(default="", max_length=300)


@router.post("/doctors/{doctor_id}/profile")
async def profile_action(doctor_id: int, body: ProfileAction, user: AdminUser, db: DB):
    """Gate I decisions. Appeals must be decided by a different admin than the one who rejected."""
    from app.services import verification as v

    _require_super(user)
    d = await db.get(Doctor, doctor_id)
    if not d:
        raise HTTPException(404, "Doctor not found")
    msg = body.message.strip()
    appeal = d.profile_status == "rejected" and d.appealed_at and d.appeal_note
    if appeal and body.action in ("approve", "reject") and d.decided_by == user.id:
        raise HTTPException(409, "You rejected this doctor, so a different admin must decide the appeal")
    now = now_local()
    if body.action == "approve":
        if not body.registry_result or body.registry_result == "not_found":
            raise HTTPException(422, "Record what you checked: found on the central register, or a valid certificate")
        d.profile_status, d.registry_result, d.registry_checked_at = "verified", body.registry_result, now
        d.registry_note, d.profile_note, d.decided_by = body.registry_note.strip() or None, None, user.id
        title, text = "Your profile is verified", "Patients see you once a facility has also confirmed you."
    elif body.action == "request_docs":
        d.profile_status, d.registry_result, d.registry_note = "needs_info", "not_found", body.registry_note.strip() or None
        d.profile_note = msg or v.DIGILOCKER_PROMPT
        title, text = "Please upload a document", d.profile_note
    elif body.action == "reject":
        if len(msg) < 5:
            raise HTTPException(422, "Give the reason. The doctor sees it and can appeal.")
        d.profile_status, d.profile_note, d.decided_by = "rejected", msg, user.id
        title, text = "Your profile wasn't approved", msg
    elif body.action == "suspend":
        if len(msg) < 5:
            raise HTTPException(422, "Give the reason for suspending")
        d.profile_status, d.profile_note = "suspended", msg
        title, text = "Your account is suspended", msg
    elif body.action == "reinstate":
        if d.profile_status != "suspended":
            raise HTTPException(409, "Only a suspended doctor can be reinstated")
        d.profile_status, d.profile_note = "in_review", "Your account is being reviewed again."
        title, text = "Your profile is being reviewed again", ""
    else:  # recheck_ok: yearly central register re-check passed
        d.registry_checked_at, d.registry_result = now, "found"
        title = text = None
    if appeal and body.action in ("approve", "reject"):
        d.appeal_note = None  # decided; appealed_at stays so it can't be appealed twice
    await v.refresh_badge(db, d)
    docs_seen = [x for x in await db.scalars(select(DoctorDocument.id).where(DoctorDocument.doctor_id == d.id))]
    await audit(db, user.id, f"profile.{body.action}", "doctor", d.id,
                {"message": msg or None, "registry": body.registry_result, "appeal": bool(appeal), "documents_viewed": docs_seen})
    if title:
        await notify(db, d.user_id, "verified" if body.action == "approve" else "back", title, text or "", "/doctor/onboarding")
    await db.commit()
    return {"ok": True, "profile_status": d.profile_status, "verification_status": d.verification_status.value}


class FacilityAction(BaseModel):
    action: Literal["approve", "request_docs", "reject", "confirm_by_phone"]
    message: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=20)  # number used for the phone confirmation


@router.post("/workplaces/{workplace_id}")
async def facility_action(workplace_id: int, body: FacilityAction, user: AdminUser, db: DB):
    """Gate II decisions, and gate III confirmation by phone when there's no working contact."""
    from app.services import verification as v

    _require_super(user)
    w = await db.scalar(select(Workplace).where(Workplace.id == workplace_id).options(selectinload(Workplace.clinic)))
    if not w:
        raise HTTPException(404, "Facility not found")
    d = await db.get(Doctor, w.doctor_id)
    msg = body.message.strip()
    if body.action == "approve":
        w.status, w.note = WorkplaceStatus.verified, None
    elif body.action in ("request_docs", "reject"):
        if len(msg) < 5:
            raise HTTPException(422, "Tell the doctor what's needed")
        w.status, w.note = (WorkplaceStatus.needs_info if body.action == "request_docs" else WorkplaceStatus.rejected), msg
    else:
        if len(body.phone.strip()) < 8:
            raise HTTPException(422, "Record the number you called (from ROHINI, OGD or the certificate)")
        w.confirm_status, w.confirmed_via, w.confirmed_at = "approved", "phone", now_local()
        w.confirm_token_hash, w.dev_link = None, None
    await v.refresh_badge(db, d)
    await audit(db, user.id, f"facility.{body.action}", "workplace", w.id, {"message": msg or None, "phone": body.phone.strip() or None})
    label = {"approve": "is verified", "request_docs": "needs a document", "reject": "wasn't approved",
             "confirm_by_phone": "confirmed you by phone"}[body.action]
    await notify(db, d.user_id, "verified" if body.action in ("approve", "confirm_by_phone") else "back",
                 f"{w.clinic.name} {label}", msg, "/doctor/onboarding")
    await db.commit()
    return {"ok": True}


@router.post("/practices", status_code=201)
async def add_practice(body: PracticeCreateIn, user: AdminUser, db: DB):
    """Attach a doctor to a clinic (or give them a video practice)."""
    if body.mode == "in_clinic" and not body.clinic_id:
        raise HTTPException(422, "Pick a clinic for in-clinic consults")
    if not _is_super(user):
        if body.mode != "in_clinic" or body.clinic_id != user.clinic_id:
            raise HTTPException(403, "You can only add doctors to your own clinic")
    if not await db.get(Doctor, body.doctor_id):
        raise HTTPException(404, "Doctor not found")
    if body.clinic_id and not await db.get(Clinic, body.clinic_id):
        raise HTTPException(404, "Clinic not found")
    p = Practice(
        doctor_id=body.doctor_id,
        clinic_id=body.clinic_id if body.mode == "in_clinic" else None,
        mode=ConsultMode(body.mode),
        fee=body.fee,
        slot_minutes=body.slot_minutes,
    )
    db.add(p)
    await db.commit()
    return {"id": p.id}


# ---------------------------------------------------------------- clinics


@router.get("/clinics")
async def list_clinics(user: AdminUser, db: DB):
    stmt = select(Clinic).order_by(Clinic.city, Clinic.name)
    if not _is_super(user):
        stmt = stmt.where(Clinic.id == user.clinic_id)
    clinics = list(await db.scalars(stmt))
    counts = dict(
        (await db.execute(
            select(Practice.clinic_id, func.count(func.distinct(Practice.doctor_id)))
            .where(Practice.clinic_id.is_not(None))
            .group_by(Practice.clinic_id)
        )).all()
    )
    return [{**clinic_out(c), "doctor_count": counts.get(c.id, 0)} for c in clinics]


@router.post("/clinics", status_code=201)
async def create_clinic(body: ClinicIn, user: AdminUser, db: DB):
    _require_super(user)
    c = Clinic(**body.model_dump())
    db.add(c)
    await db.commit()
    return clinic_out(c)


@router.patch("/clinics/{clinic_id}")
async def update_clinic(clinic_id: int, body: ClinicIn, user: AdminUser, db: DB):
    if not _is_super(user) and user.clinic_id != clinic_id:
        raise HTTPException(403, "You can only edit your own clinic")
    c = await db.get(Clinic, clinic_id)
    if not c:
        raise HTTPException(404, "Clinic not found")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    await db.commit()
    return clinic_out(c)


# ---------------------------------------------------------------- bookings & patients


@router.get("/appointments")
async def list_appointments(
    user: AdminUser,
    db: DB,
    scope: Literal["today", "upcoming", "past", "all"] = "today",
    status: AppointmentStatus | None = None,
    mode: ConsultMode | None = None,
    q: str = "",
):
    today = today_local()
    stmt = _scope_appointments(select(Appointment), user).options(*APPT_OPTS)
    if scope == "today":
        stmt = stmt.where(Appointment.visit_date == today)
    elif scope == "upcoming":
        stmt = stmt.where(Appointment.visit_date > today)
    elif scope == "past":
        stmt = stmt.where(Appointment.visit_date < today)
    if status:
        stmt = stmt.where(Appointment.status == status)
    if mode:
        stmt = stmt.where(Appointment.mode == mode)
    if q:
        stmt = stmt.join(PatientProfile, PatientProfile.id == Appointment.patient_profile_id).where(
            or_(func.lower(PatientProfile.name).like(f"%{q.lower()}%"), Appointment.code == q.upper())
        )
    stmt = stmt.order_by(Appointment.visit_date.desc(), Appointment.start_at.asc()).limit(300)
    return [appointment_out(a) for a in await db.scalars(stmt)]


@router.get("/patients")
async def list_patients(user: AdminUser, db: DB, q: str = ""):
    stmt = (
        select(
            PatientProfile,
            func.count(Appointment.id),
            func.max(Appointment.visit_date),
        )
        .join(Appointment, Appointment.patient_profile_id == PatientProfile.id)
        .options(selectinload(PatientProfile.user))
        .group_by(PatientProfile.id)
        .order_by(func.max(Appointment.visit_date).desc())
        .limit(300)
    )
    if not _is_super(user):
        stmt = stmt.join(Practice, Practice.id == Appointment.practice_id).where(Practice.clinic_id == user.clinic_id)
    if q:
        stmt = stmt.where(func.lower(PatientProfile.name).like(f"%{q.lower()}%"))
    rows = await db.execute(stmt)
    return [
        {
            "id": p.id,
            "name": p.name,
            "relation": p.relation,
            "phone": p.phone or (p.user.phone if p.user else None),
            "email": p.user.email if p.user else None,
            "walk_in": p.user_id is None,
            "visits": n,
            "last_visit": iso(last),
        }
        for p, n, last in rows
    ]


# ---------------------------------------------------------------- day closures


async def _closures(db, user: User, day) -> list[QueueSession]:
    stmt = (
        select(QueueSession)
        .join(Practice, Practice.id == QueueSession.practice_id)
        .where(QueueSession.visit_date == day, QueueSession.closed_at.is_not(None))
    )
    if not _is_super(user):
        stmt = stmt.where(Practice.clinic_id == user.clinic_id)
    return list(await db.scalars(stmt))


@router.get("/closures")
async def list_closures(user: AdminUser, db: DB):
    """Clinics a doctor closed today. Only an admin can reopen them."""
    out = []
    for s in await _closures(db, user, today_local()):
        p = await db.scalar(
            select(Practice).where(Practice.id == s.practice_id)
            .options(selectinload(Practice.clinic), selectinload(Practice.doctor).selectinload(Doctor.user))
        )
        out.append({
            "practice_id": s.practice_id,
            "doctor": p.doctor.user.full_name,
            "clinic": p.clinic.name if p.clinic else "Video",
            "reason": s.notice,
            "closed_at": iso(s.closed_at),
        })
    return out


@router.post("/closures/{practice_id}/reopen")
async def reopen_day(practice_id: int, user: AdminUser, db: DB):
    """Undo a doctor's 'Close today'. Cancelled bookings stay cancelled; patients already got a rebook link."""
    s = next((x for x in await _closures(db, user, today_local()) if x.practice_id == practice_id), None)
    if not s:
        raise HTTPException(404, "No closed clinic day found for this practice today")
    await audit(db, user.id, "day.reopen", "practice", practice_id)
    s.closed_at = None
    s.ended_at = None
    s.notice = None
    s.paused_until = None
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- audit and delivery


@router.get("/audit")
async def audit_log(user: AdminUser, db: DB, entity: str = "", entity_id: str = "", limit: int = 100):
    from app.models import AuditLog, OutboxEvent

    _require_super(user)
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id).order_by(AuditLog.id.desc())
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    rows = (await db.execute(stmt.limit(min(limit, 500)))).all()
    counts = dict((await db.execute(select(OutboxEvent.status, func.count(OutboxEvent.id)).group_by(OutboxEvent.status))).all())
    failing = list(await db.scalars(
        select(OutboxEvent).where(OutboxEvent.status.in_(("dead", "pending")), OutboxEvent.attempts > 0)
        .order_by(OutboxEvent.id.desc()).limit(20)
    ))
    return {
        "entries": [
            {"id": a.id, "at": iso(a.at), "actor": name or "System", "action": a.action, "entity": a.entity,
             "entity_id": a.entity_id, "detail": a.detail, "ip": a.ip}
            for a, name in rows
        ],
        "outbox": {
            "counts": counts,
            "problems": [{"id": e.id, "event": e.event_type, "status": e.status, "attempts": e.attempts,
                          "last_error": e.last_error, "created_at": iso(e.created_at)} for e in failing],
        },
    }
