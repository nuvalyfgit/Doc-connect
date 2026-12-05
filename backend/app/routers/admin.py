"""Admin / clinic dashboard.

super_admin  sees and manages everything.
clinic_admin sees only their own clinic: its doctors, bookings and patients.
"""

from collections import defaultdict
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.deps import DB, AdminUser, AdminUserEnrolling
from app.loaders import APPT_OPTS, DOCTOR_OPTS
from app.models import (
    Appointment,
    AppointmentStatus,
    Clinic,
    ConsultMode,
    Doctor,
    DoctorDocument,
    PatientProfile,
    Practice,
    QueueSession,
    RecoveryCode,
    Role,
    User,
    VerificationStatus,
    Workplace,
    WorkplaceStatus,
)
from app.routers.onboarding import workplace_out
from app.schemas import ClinicIn, PracticeCreateIn
from app.serializers import appointment_out, clinic_out, doctor_out, iso, practice_out, user_out
from app.services import platform_settings
from app.services.audit import audit
from app.services.clock import now_local, today_local
from app.services.doctor_stats import stats_for
from app.services.notify import notify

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
    return stmt.join(Practice, Practice.id == Appointment.practice_id).where(
        Practice.clinic_id == u.clinic_id
    )


@router.get("/me")
async def admin_me(user: AdminUserEnrolling, db: DB):
    """Reachable before MFA enrolment is finished, so the dashboard knows who is signed
    in and can send them to the setup screen rather than to a wall of 403s."""
    from app.services import mfa

    clinic = await db.get(Clinic, user.clinic_id) if user.clinic_id else None
    return {
        "user": user_out(user),
        "clinic": clinic_out(clinic),
        "is_super": _is_super(user),
        "mfa": {"required": mfa.required_for(user), "enrolled": mfa.is_enrolled(user)},
    }


@router.get("/overview")
async def overview(user: AdminUser, db: DB):
    """The admin dashboard's headline numbers.

    Task P2-06. This used to issue about 33 sequential round trips: a 14-day loop doing
    two COUNTs per day, plus a dozen more for the tiles. The dashboard polls it every
    30 seconds, so that was ~66 queries a minute per open admin tab for data that one
    GROUP BY can produce.

    Now three queries:
      1. appointments in the 30-day window, grouped by day / status / mode — the daily
         series, the tiles and the drop rate all fall out of the same rows
      2. today's live counts, grouped by status
      3. the doctor and clinic counts
      4. the doctors still pending, sorted by who they are waiting on (see below)

    Only the SQL changed; the response shape is identical.
    """
    today = today_local()
    window_start = today - timedelta(days=29)
    chart_start = today - timedelta(days=13)

    # --- 1. one pass over the window, grouped three ways at once ------------------
    rows = (
        await db.execute(
            _scope_appointments(
                select(
                    Appointment.visit_date,
                    Appointment.status,
                    Appointment.mode,
                    func.count(Appointment.id),
                    func.coalesce(func.sum(Appointment.fee), 0),
                ),
                user,
            )
            .where(Appointment.visit_date >= window_start)
            .group_by(Appointment.visit_date, Appointment.status, Appointment.mode)
        )
    ).all()

    per_day: dict[date, dict[str, int]] = defaultdict(lambda: {"booked": 0, "completed": 0})
    by_mode: dict[str, int] = defaultdict(int)
    revenue_30 = total_30 = cancelled_30 = 0

    for visit_date, status, mode, count, fees in rows:
        total_30 += count
        by_mode[mode.value] += count
        if status is AppointmentStatus.completed:
            revenue_30 += int(fees)
        if status in (AppointmentStatus.cancelled, AppointmentStatus.no_show):
            cancelled_30 += count
        if visit_date >= chart_start:
            day = per_day[visit_date]
            if status is not AppointmentStatus.cancelled:
                day["booked"] += count
            if status is AppointmentStatus.completed:
                day["completed"] += count

    # Every day in the range appears, including the quiet ones — a missing day would
    # make the chart lie by compressing the gap.
    daily = [
        {
            "date": (d := chart_start + timedelta(days=i)).isoformat(),
            "booked": per_day[d]["booked"],
            "completed": per_day[d]["completed"],
        }
        for i in range(14)
    ]

    # --- 2. today, by status ------------------------------------------------------
    today_rows = dict(
        (
            await db.execute(
                _scope_appointments(select(Appointment.status, func.count(Appointment.id)), user)
                .where(Appointment.visit_date == today)
                .group_by(Appointment.status)
            )
        ).all()
    )
    today_total = sum(n for st, n in today_rows.items() if st is not AppointmentStatus.cancelled)

    # --- 3. doctor and clinic counts ---------------------------------------------
    doctor_counts_stmt = select(Doctor.verification_status, func.count(Doctor.id)).group_by(
        Doctor.verification_status
    )
    if not _is_super(user):
        doctor_counts_stmt = doctor_counts_stmt.where(Doctor.id.in_(_clinic_doctor_ids(user.clinic_id)))
    doctor_counts = dict((await db.execute(doctor_counts_stmt)).all())
    needs_admin, waiting_on_others = await _pending_breakdown(db, user)

    return {
        "today": today_total,
        "live_now": today_rows.get(AppointmentStatus.in_consult, 0),
        "waiting_now": today_rows.get(AppointmentStatus.confirmed, 0)
        + today_rows.get(AppointmentStatus.checked_in, 0),
        "revenue_30d": revenue_30,
        "doctors": doctor_counts.get(VerificationStatus.verified, 0),
        # Only the doctors in the "To review" tab: the tile says "needs review" and links
        # there. It used to count every pending doctor, including those waiting on the
        # doctor (documents asked for) or on the facility's reception (gate III), so the
        # tile could say 1 while the tab it links to was empty.
        "pending_verification": needs_admin,
        "pending_waiting": waiting_on_others,
        "clinics": (await db.scalar(select(func.count(Clinic.id)))) if _is_super(user) else 1,
        "patients": (
            await db.scalar(select(func.count(User.id)).where(User.role == Role.patient))
            if _is_super(user)
            else None
        ),
        "drop_rate_30d": round(100 * cancelled_30 / total_30) if total_30 else 0,
        "by_mode_30d": dict(by_mode),
        "daily": daily,
    }


# ---------------------------------------------------------------- doctors


QUEUES = ("review", "needs_docs", "appeals", "recheck", "verified", "rejected", "suspended", "onboarding")


def _reaches_doctor(w: Workplace, doctor_user: User) -> bool:
    """True when a facility's reception contact is the doctor's own phone or email, so
    the doctor could have confirmed themselves at gate III (product review 3.10). New
    workplaces are refused this at onboarding; this flags any saved before that rule."""
    email = (w.reception_email or "").lower()
    if email and email == (doctor_user.email or "").lower():
        return True
    own = "".join(c for c in (doctor_user.phone or "") if c.isdigit())[-10:]
    return bool(own and w.reception_phone and w.reception_phone[-10:] == own)


async def _pending_breakdown(db, user: User) -> tuple[int, int]:
    """Doctors not yet visible to patients, split into (waiting on an admin, waiting on
    someone else). Uses _queue_of, so the first number is exactly the "To review" tab."""
    # One query, not two: the overview is polled every 30 seconds and is held to a handful
    # of queries (test_admin_overview). _queue_of only asks whether any facility is in
    # review, so that is all that is fetched per doctor.
    facility_in_review = (
        select(Workplace.id)
        .where(Workplace.doctor_id == Doctor.id, Workplace.status == WorkplaceStatus.in_review)
        .exists()
    )
    stmt = select(Doctor, facility_in_review).where(Doctor.verification_status == VerificationStatus.pending)
    if not _is_super(user):
        stmt = stmt.where(Doctor.id.in_(_clinic_doctor_ids(user.clinic_id)))
    pending = (await db.execute(stmt)).all()
    now = now_local()
    in_review = [SimpleNamespace(status=WorkplaceStatus.in_review)]
    review = sum(1 for d, flagged in pending if "review" in _queue_of(d, in_review if flagged else [], now))
    return review, len(pending) - review


def _queue_of(d: Doctor, wps: list, now) -> set[str]:
    q = set()
    ps = d.profile_status or ("verified" if d.verification_status == VerificationStatus.verified else "draft")
    if ps == "in_review" or (
        ps in ("verified", "needs_info") and any(w.status == WorkplaceStatus.in_review for w in wps)
    ):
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
    from app.models import DoctorDocument
    from app.services import verification as v

    stmt = (
        select(Doctor)
        .join(User, User.id == Doctor.user_id)
        .options(*DOCTOR_OPTS)
        .order_by(Doctor.created_at.desc())
    )
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.full_name).like(like), func.lower(Doctor.registration_no).like(like))
        )
    if not _is_super(user):
        stmt = stmt.where(Doctor.id.in_(_clinic_doctor_ids(user.clinic_id)))
    doctors = list(await db.scalars(stmt))
    ids = [d.id for d in doctors]
    wps: dict[int, list] = {}
    docs: dict[int, list] = {}
    if ids:
        for w in await db.scalars(
            select(Workplace)
            .where(Workplace.doctor_id.in_(ids))
            .options(
                selectinload(Workplace.clinic), selectinload(Workplace.practice).selectinload(Practice.rules)
            )
            .order_by(Workplace.id)
        ):
            wps.setdefault(w.doctor_id, []).append(w)
        for x in await db.scalars(
            select(DoctorDocument).where(DoctorDocument.doctor_id.in_(ids)).order_by(DoctorDocument.id)
        ):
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
            upcoming = (
                await db.scalar(
                    select(func.count(Appointment.id)).where(
                        Appointment.doctor_id == d.id,
                        Appointment.visit_date >= now.date(),
                        Appointment.status.in_((AppointmentStatus.confirmed, AppointmentStatus.checked_in)),
                    )
                )
                or 0
            )
        out.append(
            {
                **doctor_out(d, stats[d.id]),
                "email": None if d.user.email.endswith(".invalid") else d.user.email,
                "phone": d.user.phone,
                "is_active": d.user.is_active,
                "applied_at": iso(d.created_at),
                "submitted_at": iso(d.submitted_at),
                "waiting_hours": int((now - d.submitted_at).total_seconds() // 3600)
                if d.submitted_at and "review" in queues
                else None,
                "queues": sorted(queues),
                "system": d.system_of_medicine,
                "register": sys["register"],
                "lookup_url": sys["lookup"],
                "degree": sys["degree"],
                "registration_year": d.registration_year,
                "profile_status": d.profile_status,
                "profile_note": d.profile_note,
                "registry_result": d.registry_result,
                "registry_note": d.registry_note,
                "registry_checked_at": iso(d.registry_checked_at),
                "digilocker_unavailable": bool(d.digilocker_unavailable),
                "decided_by": d.decided_by,
                "appeal_note": d.appeal_note,
                "appealed_at": iso(d.appealed_at),
                "upcoming_bookings": upcoming,
                "rohini_lookup": v.ROHINI_LOOKUP,
                "documents": [v.doc_out(x) for x in docs.get(d.id, []) if x.workplace_id is None],
                "workplaces": [
                    {**workplace_out(w, docs.get(d.id, [])), "contact_is_doctors": _reaches_doctor(w, d.user)}
                    for w in wps.get(d.id, [])
                ],
                "practices": [practice_out(p) for p in d.practices],
            }
        )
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
            raise HTTPException(
                422, "Record what you checked: found on the central register, or a valid certificate"
            )
        d.profile_status, d.registry_result, d.registry_checked_at = "verified", body.registry_result, now
        d.registry_note, d.profile_note, d.decided_by = body.registry_note.strip() or None, None, user.id
        title, text = "Your profile is verified", "Patients see you once a facility has also confirmed you."
    elif body.action == "request_docs":
        d.profile_status, d.registry_result, d.registry_note = (
            "needs_info",
            "not_found",
            body.registry_note.strip() or None,
        )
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
    docs_seen = list(await db.scalars(select(DoctorDocument.id).where(DoctorDocument.doctor_id == d.id)))
    await audit(
        db,
        user.id,
        f"profile.{body.action}",
        "doctor",
        d.id,
        {
            "message": msg or None,
            "registry": body.registry_result,
            "appeal": bool(appeal),
            "documents_viewed": docs_seen,
        },
    )
    if title:
        await notify(
            db,
            d.user_id,
            "verified" if body.action == "approve" else "back",
            title,
            text or "",
            "/doctor/onboarding",
        )
    await db.commit()
    return {
        "ok": True,
        "profile_status": d.profile_status,
        "verification_status": d.verification_status.value,
    }


class FacilityAction(BaseModel):
    action: Literal["approve", "request_docs", "reject", "confirm_by_phone"]
    message: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=20)  # number used for the phone confirmation


@router.post("/workplaces/{workplace_id}")
async def facility_action(workplace_id: int, body: FacilityAction, user: AdminUser, db: DB):
    """Gate II decisions, and gate III confirmation by phone when there's no working contact."""
    from app.services import verification as v

    _require_super(user)
    w = await db.scalar(
        select(Workplace).where(Workplace.id == workplace_id).options(selectinload(Workplace.clinic))
    )
    if not w:
        raise HTTPException(404, "Facility not found")
    d = await db.get(Doctor, w.doctor_id)
    msg = body.message.strip()
    if body.action == "approve":
        w.status, w.note = WorkplaceStatus.verified, None
    elif body.action in ("request_docs", "reject"):
        if len(msg) < 5:
            raise HTTPException(422, "Tell the doctor what's needed")
        w.status, w.note = (
            (WorkplaceStatus.needs_info if body.action == "request_docs" else WorkplaceStatus.rejected),
            msg,
        )
    else:
        if len(body.phone.strip()) < 8:
            raise HTTPException(422, "Record the number you called (from ROHINI, OGD or the certificate)")
        w.confirm_status, w.confirmed_via, w.confirmed_at = "approved", "phone", now_local()
        w.confirm_token_hash, w.dev_link = None, None
    await v.refresh_badge(db, d)
    await audit(
        db,
        user.id,
        f"facility.{body.action}",
        "workplace",
        w.id,
        {"message": msg or None, "phone": body.phone.strip() or None},
    )
    label = {
        "approve": "is verified",
        "request_docs": "needs a document",
        "reject": "wasn't approved",
        "confirm_by_phone": "confirmed you by phone",
    }[body.action]
    await notify(
        db,
        d.user_id,
        "verified" if body.action in ("approve", "confirm_by_phone") else "back",
        f"{w.clinic.name} {label}",
        msg,
        "/doctor/onboarding",
    )
    await db.commit()
    return {"ok": True}


@router.post("/practices", status_code=201)
async def add_practice(body: PracticeCreateIn, user: AdminUser, db: DB):
    """Attach a doctor to a clinic (or give them a video practice)."""
    if body.mode == "in_clinic" and not body.clinic_id:
        raise HTTPException(422, "Pick a clinic for in-clinic consults")
    if not _is_super(user) and (body.mode != "in_clinic" or body.clinic_id != user.clinic_id):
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
        (
            await db.execute(
                select(Practice.clinic_id, func.count(func.distinct(Practice.doctor_id)))
                .where(Practice.clinic_id.is_not(None))
                .group_by(Practice.clinic_id)
            )
        ).all()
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
        stmt = stmt.join(Practice, Practice.id == Appointment.practice_id).where(
            Practice.clinic_id == user.clinic_id
        )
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
    # Task P2-10: one query per closed practice before. Fetched in a single pass now.
    sessions = await _closures(db, user, today_local())
    if not sessions:
        return []
    practices = {
        practice.id: practice
        for practice in await db.scalars(
            select(Practice)
            .where(Practice.id.in_([s.practice_id for s in sessions]))
            .options(
                selectinload(Practice.clinic),
                selectinload(Practice.doctor).selectinload(Doctor.user),
            )
        )
    }
    out = []
    for session in sessions:
        practice = practices.get(session.practice_id)
        if practice is None:
            continue  # the practice was deleted after the day was closed
        out.append(
            {
                "practice_id": session.practice_id,
                "doctor": practice.doctor.user.full_name,
                "clinic": practice.clinic.name if practice.clinic else "Video",
                "reason": session.notice,
                "closed_at": iso(session.closed_at),
            }
        )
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
    stmt = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .order_by(AuditLog.id.desc())
    )
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    rows = (await db.execute(stmt.limit(min(limit, 500)))).all()
    counts = dict(
        (
            await db.execute(
                select(OutboxEvent.status, func.count(OutboxEvent.id)).group_by(OutboxEvent.status)
            )
        ).all()
    )
    failing = list(
        await db.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.status.in_(("dead", "pending")), OutboxEvent.attempts > 0)
            .order_by(OutboxEvent.id.desc())
            .limit(20)
        )
    )
    return {
        "entries": [
            {
                "id": a.id,
                "at": iso(a.at),
                "actor": name or "System",
                "action": a.action,
                "entity": a.entity,
                "entity_id": a.entity_id,
                "detail": a.detail,
                "ip": a.ip,
            }
            for a, name in rows
        ],
        "outbox": {
            "counts": counts,
            "problems": [
                {
                    "id": e.id,
                    "event": e.event_type,
                    "status": e.status,
                    "attempts": e.attempts,
                    "last_error": e.last_error,
                    "created_at": iso(e.created_at),
                }
                for e in failing
            ],
        },
    }


# ---------------------------------------------------------------- second factor (P0-28)


class MfaEnrolIn(BaseModel):
    code: str = Field(min_length=6, max_length=10)


@router.get("/mfa")
async def mfa_status(user: AdminUserEnrolling, db: DB):
    from app.services import mfa

    return {
        "required": mfa.required_for(user),
        "enrolled": mfa.is_enrolled(user),
        "recovery_codes_remaining": await mfa.remaining_recovery_codes(db, user.id),
    }


@router.post("/mfa/start")
async def mfa_start(user: AdminUserEnrolling, db: DB):
    """Hand back a fresh secret and its otpauth:// URI for the authenticator app.

    The secret is stored but stays inactive until /mfa/confirm proves the operator can
    actually produce a code from it — otherwise a mistyped setup would lock them out.
    Calling this again before confirming replaces the pending secret.
    """
    from app.services import mfa

    if mfa.is_enrolled(user):
        raise HTTPException(409, "A second factor is already set up. Reset it first.")
    secret = mfa.new_secret()
    user.totp_secret = secret
    user.totp_enabled_at = None
    await audit(db, user.id, "mfa.start", "user", user.id)
    await db.commit()
    return {"secret": secret, "otpauth_uri": mfa.provisioning_uri(user, secret)}


@router.post("/mfa/confirm")
async def mfa_confirm(body: MfaEnrolIn, user: AdminUserEnrolling, db: DB):
    """Activate the second factor and issue recovery codes.

    The codes are shown exactly once; only their hashes are kept.
    """
    from app.services import mfa

    if not user.totp_secret:
        raise HTTPException(409, "Start the setup first")
    if mfa.is_enrolled(user):
        raise HTTPException(409, "A second factor is already set up")
    if not mfa.verify_totp(user.totp_secret, body.code, user.id):
        raise HTTPException(422, "That code isn't right. Check your authenticator app's clock.")
    user.totp_enabled_at = now_local()
    codes = await mfa.issue_recovery_codes(db, user)
    await audit(db, user.id, "mfa.enabled", "user", user.id)
    await db.commit()
    return {
        "enabled": True,
        "recovery_codes": codes,
        "note": "Save these now. Each works once, and they are not shown again.",
    }


@router.post("/mfa/recovery-codes")
async def mfa_new_recovery_codes(body: MfaEnrolIn, user: AdminUser, db: DB):
    """Replace the recovery codes. Requires a current code, so a hijacked session
    cannot quietly mint itself a new set of backdoor credentials."""
    from app.services import mfa

    if not mfa.is_enrolled(user):
        raise HTTPException(409, "Set up a second factor first")
    if not mfa.verify_totp(user.totp_secret or "", body.code, user.id):
        raise HTTPException(422, "That code isn't right")
    codes = await mfa.issue_recovery_codes(db, user)
    await audit(db, user.id, "mfa.recovery_codes_reissued", "user", user.id)
    await db.commit()
    return {"recovery_codes": codes}


@router.post("/mfa/reset/{target_user_id}")
async def mfa_reset(target_user_id: int, user: AdminUser, db: DB):
    """Clear another administrator's second factor, for a lost phone with no recovery
    code left. Platform admins only, never on yourself (that would be a way to remove
    your own second factor from a stolen session), and every session of theirs is ended."""
    from app.services import mfa, sessions

    _require_super(user)
    if target_user_id == user.id:
        raise HTTPException(403, "Ask another platform admin to reset yours")
    target = await db.get(User, target_user_id)
    if not target or target.role not in mfa.MFA_ROLES:
        raise HTTPException(404, "No administrator with that id")
    target.totp_secret = None
    target.totp_enabled_at = None
    for row in await db.scalars(select(RecoveryCode).where(RecoveryCode.user_id == target.id)):
        await db.delete(row)
    ended = await sessions.revoke_all(db, target.id, "mfa_reset")
    await audit(db, user.id, "mfa.reset", "user", target.id, {"sessions_ended": ended})
    await notify(
        db,
        target.id,
        "back",
        "Your second factor was reset",
        "A platform admin reset it. Set up your authenticator app again when you next sign in.",
        "/admin",
    )
    await db.commit()
    return {"ok": True, "sessions_ended": ended}


# ---------------------------------------------------------------- outbox operations (P1-16)


class ReplayIn(BaseModel):
    # Empty means "every dead event". Explicit ids let an operator revive one known
    # failure without re-sending a backlog they have not looked at.
    event_ids: list[int] = Field(default_factory=list, max_length=500)


@router.get("/outbox")
async def outbox_status(user: AdminUser, db: DB, status: str = "", limit: int = 50):
    """What the outbox is doing, and what has given up (task P1-16).

    `audit_log` is append-only and the outbox is the delivery record for clinical
    events, so an operator needs a way to inspect and retry failures without reaching
    for raw SQL.
    """
    from app.models import OutboxEvent

    _require_super(user)
    counts = dict(
        (
            await db.execute(
                select(OutboxEvent.status, func.count(OutboxEvent.id)).group_by(OutboxEvent.status)
            )
        ).all()
    )
    stmt = select(OutboxEvent).order_by(OutboxEvent.id.desc()).limit(min(limit, 200))
    if status:
        stmt = stmt.where(OutboxEvent.status == status)
    rows = list(await db.scalars(stmt))
    return {
        "counts": counts,
        "oldest_pending": (
            await db.scalar(
                select(func.min(OutboxEvent.next_attempt_at)).where(OutboxEvent.status == "pending")
            )
        ),
        "events": [
            {
                "id": e.id,
                "event": e.event_type,
                "aggregate_id": e.aggregate_id,
                "status": e.status,
                "attempts": e.attempts,
                "last_error": e.last_error,
                "created_at": iso(e.created_at),
                "next_attempt_at": iso(e.next_attempt_at),
                "sent_at": iso(e.sent_at),
            }
            for e in rows
        ],
    }


@router.post("/outbox/replay")
async def outbox_replay(body: ReplayIn, user: AdminUser, db: DB):
    """Re-queue dead events once the receiver is healthy again.

    An event goes dead after exhausting its backoff, which usually means the EMR was
    down for hours rather than that the event was malformed. Delivery is idempotent on
    the receiver's side (each carries an Idempotency-Key), so a replay is safe.
    """
    from app.services.outbox import replay_dead

    _require_super(user)
    revived = await replay_dead(db, body.event_ids or None)
    await audit(
        db,
        user.id,
        "outbox.replay",
        "outbox",
        None,
        {"count": revived, "ids": body.event_ids or "all dead"},
    )
    await db.commit()
    return {"replayed": revived}


@router.get("/features")
async def feature_flags(user: AdminUser):
    """Which features are on in this environment, and whether their integrations are
    actually wired up (task P1-27).

    Read-only on purpose: flags come from configuration, so changing one is a deploy
    that goes through review rather than a button that silently alters behaviour.

    `integrations` exists because several of these degrade quietly rather than failing.
    Video with no 100ms keys serves a placeholder call screen; the EMR webhook with no
    URL records events as "skipped". Both look like success from the outside, so this is
    the one place that says plainly what is live.
    """
    from app.services import features, video

    _require_super(user)
    settings = get_settings()
    return {
        "environment": settings.env,
        "features": features.snapshot(),
        "integrations": {
            "video": {
                # "100ms" means real calls; "test" means a placeholder screen.
                "provider": video.provider(),
                "live": video.provider() == "100ms",
                "subdomain": settings.hms_subdomain or None,
                "roles": {
                    "doctor": settings.hms_role_doctor,
                    "patient": settings.hms_role_patient,
                },
                "missing": [
                    name
                    for name, value in (
                        ("HMS_ACCESS_KEY", settings.hms_access_key),
                        ("HMS_SECRET", settings.hms_secret),
                        ("HMS_TEMPLATE_ID", settings.hms_template_id),
                        ("HMS_SUBDOMAIN", settings.hms_subdomain),
                    )
                    if not value
                ],
            },
            "emr_sync": {
                "live": bool(settings.emr_webhook_url),
                "signed": bool(settings.emr_webhook_secret),
            },
            "error_tracking": {"live": bool(settings.sentry_dsn)},
            "document_storage": (
                "s3" if settings.s3_bucket else ("volume" if settings.uploads_persistent else "none")
            ),
            "rate_limit_store": "redis" if settings.redis_url else "in-process",
        },
    }


# ------------------------------------------------- platform settings (commission etc.)


class SettingIn(BaseModel):
    # Validated by the registry rather than here, so the bounds live in one place and
    # the administrator gets "Marketplace commission must be between 0 and 100" instead
    # of a Pydantic field error.
    value: int


@router.get("/settings")
async def platform_settings_list(user: AdminUser, db: DB):
    """The business settings an administrator may change without a deploy.

    Separate from `/features` on purpose. Feature flags say what this *build* can do and
    change by deploying; these are commercial decisions -- the commission rate, the
    refund window -- and changing a percentage should not require shipping code.

    Each entry carries `active`, and an `inactive_reason` when false. The payment
    settings are inactive until payments are built, and saying so is the point: a
    control that looks live and does nothing is worse than no control.
    """
    _require_super(user)
    return {"settings": await platform_settings.snapshot(db)}


@router.put("/settings/{key}")
async def platform_settings_update(key: str, body: SettingIn, user: AdminUser, db: DB):
    """Change one setting. Platform admins only, and every change is audited.

    The audit entry records the old value as well as the new one, which is what makes
    the commission rate defensible later: the rate that applied to an appointment is
    whichever was in force at the moment it was booked.
    """
    _require_super(user)
    try:
        value = await platform_settings.set_int(db, key, body.value, user.id)
    except platform_settings.SettingError as e:
        # 422: the key or the value is wrong, and the message is written for a person.
        raise HTTPException(422, str(e)) from None
    await db.commit()
    return {"key": key, "value": value}


# ---------------------------------------------------------------- metrics (P1-19)


@router.get("/metrics")
async def operational_metrics(user: AdminUser, db: DB):
    """The numbers worth alerting on.

    Request latency and error rates come from the structured access log instead
    (task P1-18 puts `duration_ms` and `http_status` on every line), because sampling
    them here would be both less accurate and more expensive. What is here is the state
    a log line cannot tell you: how far behind the outbox is, whether reminders are
    still going out, and how close the connection pool is to exhaustion.

    Deliberately plain JSON rather than a Prometheus exposition format. There is no
    Prometheus to scrape it yet, and adding the client library now would be a
    dependency serving a system that does not exist. The shape maps cleanly onto one
    when it does.
    """
    from app.db import engine
    from app.models import Appointment, AppointmentStatus, OutboxEvent, UserSession
    from app.services.clock import now_local, today_local

    _require_super(user)
    now = now_local()
    today = today_local()

    outbox_counts = dict(
        (
            await db.execute(
                select(OutboxEvent.status, func.count(OutboxEvent.id)).group_by(OutboxEvent.status)
            )
        ).all()
    )
    oldest_pending = await db.scalar(
        select(func.min(OutboxEvent.next_attempt_at)).where(OutboxEvent.status == "pending")
    )
    # The number to alert on: a backlog that is merely large may be a burst, but one
    # that is *old* means delivery has stopped.
    lag_seconds = int((now - oldest_pending).total_seconds()) if oldest_pending else 0

    # Reminder health: an appointment inside the next two hours that has had no
    # reminder means the sweep is not running.
    from datetime import timedelta

    overdue_reminders = (
        await db.scalar(
            select(func.count(Appointment.id)).where(
                Appointment.status == AppointmentStatus.confirmed,
                Appointment.start_at.is_not(None),
                Appointment.start_at > now,
                Appointment.start_at <= now + timedelta(hours=2),
                Appointment.reminded_soon_at.is_(None),
                # Booked long enough ago that a reminder was due.
                Appointment.created_at < now - timedelta(hours=3),
            )
        )
        or 0
    )

    pool = engine.pool
    pool_stats: dict[str, int | None] = {}
    for attr in ("size", "checkedout", "overflow"):
        getter = getattr(pool, attr, None)
        pool_stats[attr] = getter() if callable(getter) else None

    async def appt_count(*where):
        return await db.scalar(select(func.count(Appointment.id)).where(*where)) or 0

    return {
        "at": now.isoformat(),
        "outbox": {
            "counts": outbox_counts,
            "pending": outbox_counts.get("pending", 0),
            "dead": outbox_counts.get("dead", 0),
            "lag_seconds": lag_seconds,
        },
        "reminders": {"overdue": overdue_reminders},
        "db_pool": pool_stats,
        "sessions": {
            "active": await db.scalar(
                select(func.count(UserSession.id)).where(
                    UserSession.revoked_at.is_(None), UserSession.expires_at > now
                )
            )
            or 0
        },
        "today": {
            "booked": await appt_count(
                Appointment.visit_date == today,
                Appointment.status != AppointmentStatus.cancelled,
            ),
            "waiting": await appt_count(
                Appointment.visit_date == today,
                Appointment.status.in_((AppointmentStatus.confirmed, AppointmentStatus.checked_in)),
            ),
            "in_consult": await appt_count(
                Appointment.visit_date == today,
                Appointment.status == AppointmentStatus.in_consult,
            ),
            "completed": await appt_count(
                Appointment.visit_date == today,
                Appointment.status == AppointmentStatus.completed,
            ),
        },
    }
