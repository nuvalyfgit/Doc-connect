"""Public, no-login endpoints: discovery and availability."""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.deps import DB
from app.loaders import DOCTOR_OPTS
from app.models import (
    Appointment,
    AppointmentStatus,
    Clinic,
    Doctor,
    Practice,
    Review,
    Specialty,
    User,
    VerificationStatus,
)
from app.serializers import doctor_out, iso, practice_out
from app.services.clock import today_local
from app.services.doctor_stats import stats_for
from app.services.queue import queue_state
from app.services.slots import availability, first_open

router = APIRouter(prefix="/api", tags=["public"])

SEARCH_DAYS = 7


@router.get("/specialties")
async def specialties(db: DB):
    rows = await db.execute(
        select(Specialty, func.count(Doctor.id))
        .outerjoin(
            Doctor,
            (Doctor.specialty_id == Specialty.id)
            & (Doctor.verification_status == VerificationStatus.verified),
        )
        .group_by(Specialty.id)
        .order_by(Specialty.name)
    )
    return [
        {"id": s.id, "name": s.name, "slug": s.slug, "blurb": s.blurb, "doctor_count": n}
        for s, n in rows
    ]


@router.get("/cities")
async def cities(db: DB):
    rows = await db.execute(
        select(Clinic.city, Clinic.locality).where(Clinic.is_active).distinct().order_by(Clinic.city)
    )
    out: dict[str, list[str]] = {}
    for city, loc in rows:
        out.setdefault(city, []).append(loc)
    return [{"city": c, "localities": sorted(set(l))} for c, l in out.items()]


@router.get("/stats")
async def public_stats(db: DB):
    doctors = await db.scalar(
        select(func.count(Doctor.id)).where(Doctor.verification_status == VerificationStatus.verified)
    )
    clinics = await db.scalar(select(func.count(Clinic.id)).where(Clinic.is_active))
    visits = await db.scalar(
        select(func.count(Appointment.id)).where(Appointment.status == AppointmentStatus.completed)
    )
    avg_rating = await db.scalar(select(func.avg(Review.rating)))
    return {
        "doctors": doctors or 0,
        "clinics": clinics or 0,
        "visits": visits or 0,
        "avg_rating": round(float(avg_rating), 1) if avg_rating else None,
    }


def _matches(d: Doctor, q: str) -> int:
    """Crude relevance: 3 name, 2 specialty/symptom, 1 clinic/locality. 0 = no match."""
    q = q.lower().strip()
    if not q:
        return 1
    score = 0
    words = [w for w in q.split() if len(w) > 1]
    name = d.user.full_name.lower()
    spec = f"{d.specialty.name} {d.specialty.keywords}".lower()
    places = " ".join(
        f"{p.clinic.name} {p.clinic.locality}".lower() for p in d.practices if p.clinic
    )
    for w in words:
        if w in name:
            score += 3
        if w in spec:
            score += 2
        if w in places:
            score += 1
    return score


@router.get("/doctors")
async def search_doctors(
    db: DB,
    q: str = "",
    specialty: str | None = None,
    city: str | None = None,
    locality: str | None = None,
    mode: Literal["in_clinic", "video"] | None = None,
    gender: Literal["male", "female"] | None = None,
    max_fee: int | None = Query(default=None, ge=0),
    available_today: bool = False,
    sort: Literal["best", "soonest", "fee", "experience"] = "best",
    limit: int = Query(default=30, ge=1, le=100),
):
    stmt = (
        select(Doctor)
        .join(User, User.id == Doctor.user_id)
        .where(Doctor.verification_status == VerificationStatus.verified, User.is_active)
        .options(*DOCTOR_OPTS)
    )
    if specialty:
        stmt = stmt.join(Specialty, Specialty.id == Doctor.specialty_id).where(Specialty.slug == specialty)
    if gender:
        stmt = stmt.where(Doctor.gender == gender)
    doctors = list(await db.scalars(stmt))

    today = today_local()
    rows = []
    for d in doctors:
        rel = _matches(d, q)
        if rel == 0:
            continue
        practices = [p for p in d.practices if p.is_active]
        if mode:
            practices = [p for p in practices if p.mode.value == mode]
        if city:
            practices = [p for p in practices if p.mode.value == "video" or (p.clinic and p.clinic.city.lower() == city.lower())]
        if locality:
            practices = [p for p in practices if p.clinic and p.clinic.locality.lower() == locality.lower()]
        if max_fee is not None:
            practices = [p for p in practices if p.fee <= max_fee]
        if practices:
            rows.append((d, rel, practices))

    all_practices = [p for _, _, ps in rows for p in ps]
    avail = await availability(db, all_practices, today, SEARCH_DAYS)
    stats = await stats_for(db, [d.id for d, _, _ in rows])

    results = []
    for d, rel, practices in rows:
        options = []
        for p in practices:
            day, slots = first_open(avail.get(p.id, {}))
            options.append(
                {
                    **practice_out(p),
                    "next_day": iso(day),
                    "next_slots": [iso(s.start) for s in slots],
                }
            )
        soonest = min((o["next_slots"][0] for o in options if o["next_slots"]), default=None)
        if available_today and not (soonest and soonest[:10] == today.isoformat()):
            continue
        s = stats[d.id]
        results.append(
            {
                **doctor_out(d, s),
                "practices": options,
                "next_available": soonest,
                "min_fee": min(p.fee for p in practices),
                "_rel": rel,
            }
        )

    def best_key(r):
        on_time = (r["on_time_pct"] or 70) / 100
        rating = (r["rating"] or 4.0) / 5
        soon = 1.0 if r["next_available"] else 0.4
        return -(r["_rel"] * 2 + on_time * 1.5 + rating + soon)

    keys = {
        "best": best_key,
        "soonest": lambda r: r["next_available"] or "9999",
        "fee": lambda r: r["min_fee"],
        "experience": lambda r: -r["experience_years"],
    }
    results.sort(key=keys[sort])
    for r in results:
        r.pop("_rel")
    return {"count": len(results), "results": results[:limit]}


async def _verified_doctor(db, doctor_id: int) -> Doctor:
    d = await db.scalar(select(Doctor).where(Doctor.id == doctor_id).options(*DOCTOR_OPTS))
    if not d or d.verification_status != VerificationStatus.verified:
        raise HTTPException(404, "Doctor not found")
    return d


@router.get("/doctors/{doctor_id}")
async def doctor_detail(doctor_id: int, db: DB):
    d = await _verified_doctor(db, doctor_id)
    stats = (await stats_for(db, [d.id]))[d.id]
    reviews = await db.execute(
        select(Review, Appointment.mode)
        .join(Appointment, Appointment.id == Review.appointment_id)
        .where(Review.doctor_id == d.id)
        .order_by(Review.created_at.desc())
        .limit(10)
    )
    return {
        **doctor_out(d, stats),
        "practices": [practice_out(p) for p in d.practices if p.is_active],
        "reviews": [
            {"rating": r.rating, "comment": r.comment, "mode": m.value, "created_at": iso(r.created_at)}
            for r, m in reviews
        ],
    }


@router.get("/doctors/{doctor_id}/slots")
async def doctor_slots(
    doctor_id: int,
    practice_id: int,
    db: DB,
    start: date | None = None,
    days: int = Query(default=7, ge=1, le=14),
):
    d = await _verified_doctor(db, doctor_id)
    practice = next((p for p in d.practices if p.id == practice_id and p.is_active), None)
    if not practice:
        raise HTTPException(404, "Practice not found")
    start = max(start or today_local(), today_local())
    per_day = (await availability(db, [practice], start, days))[practice.id]
    return {
        "practice": practice_out(practice),
        "days": [
            {
                "date": day.isoformat(),
                "slots": [
                    {"start": iso(s.start), "end": iso(s.end), "token": s.token, "available": s.available}
                    for s in slots
                ],
            }
            for day, slots in sorted(per_day.items())
        ],
    }


@router.get("/dr/{slug}")
async def doctor_by_slug(slug: str, db: DB):
    """The doctor's own booking page. Bookings made here carry zero commission."""
    doctor_id = await db.scalar(select(Doctor.id).where(Doctor.slug == slug.lower()))
    if not doctor_id:
        raise HTTPException(404, "Doctor not found")
    return await doctor_detail(doctor_id, db)


@router.get("/clinic-queue/{practice_id}")
async def clinic_queue(practice_id: int, db: DB):
    """Waiting-room TV and QR check-in page. Token numbers only, never patient names."""
    p = await db.scalar(
        select(Practice)
        .where(Practice.id == practice_id, Practice.is_active)
        .options(
            selectinload(Practice.clinic),
            selectinload(Practice.doctor).selectinload(Doctor.user),
            selectinload(Practice.doctor).selectinload(Doctor.specialty),
        )
    )
    if not p or p.doctor.verification_status != VerificationStatus.verified:
        raise HTTPException(404, "Clinic queue not found")
    q = await queue_state(db, p, today_local())
    s = q.session
    return {
        "practice": practice_out(p),
        "doctor": {"id": p.doctor.id, "name": p.doctor.user.full_name, "specialty": p.doctor.specialty.name, "slug": p.doctor.slug},
        "open": bool(s and s.started_at and not s.ended_at and not s.closed_at),
        "started": bool(s and s.started_at),
        "closed": bool(s and s.closed_at),
        "notice": s.notice if s else None,
        "delay_minutes": q.delay_minutes,
        "avg_consult_minutes": q.avg_consult_minutes,
        "now_serving": q.now_serving.token_no if q.now_serving else None,
        "next": [{"token": e.appointment.token_no, "eta": iso(e.eta), "here": e.appointment.status.value == "checked_in"} for e in q.waiting[:6]],
        "waiting": len(q.waiting),
        "done": len(q.done),
    }
