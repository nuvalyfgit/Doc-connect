"""Public, no-login endpoints: discovery and availability."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import case, desc, func, literal, or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.deps import DB
from app.loaders import DOCTOR_OPTS
from app.models import (
    Appointment,
    AppointmentStatus,
    Clinic,
    ConsultMode,
    Doctor,
    Practice,
    Review,
    Specialty,
    User,
    VerificationStatus,
)
from app.serializers import doctor_out, iso, practice_out
from app.services import cache
from app.services.clock import today_local
from app.services.doctor_stats import stats_for
from app.services.queue import queue_state
from app.services.ratelimit import limit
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
        {"id": s.id, "name": s.name, "slug": s.slug, "blurb": s.blurb, "doctor_count": n} for s, n in rows
    ]


@router.get("/cities")
async def cities(db: DB):
    rows = await db.execute(
        select(Clinic.city, Clinic.locality).where(Clinic.is_active).distinct().order_by(Clinic.city)
    )
    out: dict[str, list[str]] = {}
    for city, loc in rows:
        out.setdefault(city, []).append(loc)
    return [{"city": city, "localities": sorted(set(localities))} for city, localities in out.items()]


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


# Relevance weights, unchanged from the original Python scoring: a name match counts
# for most, the specialty and its symptom keywords next, the clinic's name or locality
# least. No paid placement anywhere in it — that is the product promise.
W_NAME = 3
W_SPECIALTY = 2
W_PLACE = 1

# How many candidates to pull from SQL before computing availability. Availability is
# the one thing that cannot be filtered or ordered in the database — it is generated
# from schedule rules, leave blocks and live bookings — so it is computed for a bounded
# window instead of for the whole directory (task P2-05).
#
# The consequence, stated plainly: with more matching doctors than this, `sort=soonest`
# and `available_today` rank within the window rather than across the whole directory.
# Removing that caveat needs a maintained `next_available_at` per practice, which is its
# own piece of work. Everything else — filters, text relevance, fee and experience
# ordering, and the result count — is exact at any size.
CANDIDATE_POOL = 200


def _search_words(q: str) -> list[str]:
    """Single characters are dropped: they match nearly everything and rank nothing."""
    return [w for w in q.lower().strip().split() if len(w) > 1]


def _relevance(words: list[str]):
    """Relevance as a SQL expression, mirroring the weights above.

    Was a Python loop over every verified doctor in the database. As SQL it can also
    filter — `HAVING`-style, via a WHERE on the same expression — so a non-matching
    doctor is never sent over the wire.
    """
    if not words:
        return literal(1)  # browsing with no query: everyone is equally relevant

    specialty_text = func.lower(Specialty.name + " " + Specialty.keywords)
    # Annotated because the first value is a literal and the rest are expressions;
    # without it mypy pins the narrower BindParameter type from the initialiser.
    score: ColumnElement[int] = literal(0)
    for w in words:
        pattern = f"%{w}%"
        at_a_clinic_matching = (
            select(Practice.id)
            .join(Clinic, Clinic.id == Practice.clinic_id)
            .where(
                Practice.doctor_id == Doctor.id,
                Practice.is_active,
                or_(
                    func.lower(Clinic.name).like(pattern),
                    func.lower(Clinic.locality).like(pattern),
                ),
            )
            .exists()
        )
        score = (
            score
            + case((func.lower(User.full_name).like(pattern), W_NAME), else_=0)
            + case((specialty_text.like(pattern), W_SPECIALTY), else_=0)
            + case((at_a_clinic_matching, W_PLACE), else_=0)
        )
    return score


def _practice_matches(mode: str | None, city: str | None, locality: str | None, max_fee: int | None):
    """A doctor appears only if they have an active practice passing every filter.

    Built once and used twice: as an EXISTS in SQL to decide who is returned, and as a
    Python predicate to decide which of that doctor's practices are shown. Sharing the
    definition is what stops the two drifting — a doctor listed for a practice the
    patient then cannot see is worse than not listing them.
    """

    def sql():
        conditions = [Practice.doctor_id == Doctor.id, Practice.is_active]
        if mode:
            conditions.append(Practice.mode == ConsultMode(mode))
        if max_fee is not None:
            conditions.append(Practice.fee <= max_fee)

        stmt = select(Practice.id)
        if city or locality:
            stmt = stmt.outerjoin(Clinic, Clinic.id == Practice.clinic_id)
        if city:
            # A video consult has no city and is reachable from anywhere, so it must
            # survive a city filter.
            conditions.append(
                or_(
                    Practice.mode == ConsultMode.video,
                    func.lower(Clinic.city) == city.lower(),
                )
            )
        if locality:
            conditions.append(func.lower(Clinic.locality) == locality.lower())
        return stmt.where(*conditions).exists()

    def matches(practice: Practice) -> bool:
        if not practice.is_active:
            return False
        if mode and practice.mode.value != mode:
            return False
        if max_fee is not None and practice.fee > max_fee:
            return False
        if city and not (
            practice.mode is ConsultMode.video
            or (practice.clinic and practice.clinic.city.lower() == city.lower())
        ):
            return False
        return not (
            locality and not (practice.clinic and practice.clinic.locality.lower() == locality.lower())
        )

    return sql(), matches


# Scraping the doctor directory is the obvious abuse here (task P0-29).
@router.get("/doctors", dependencies=[Depends(limit("search", 120, 60))])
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
    """Find a doctor.

    Task P2-01. This used to load every verified doctor in the database with all their
    practices and clinics, score and filter them in Python, then generate seven days of
    slots for every practice that survived. Fine at a couple of hundred doctors, seconds
    at a few thousand, and it fell over past that.

    Now the filtering, the text relevance and the ordering happen in SQL, bounded to
    CANDIDATE_POOL rows, and availability is computed only for the candidates.
    """
    words = _search_words(q)
    relevance = _relevance(words)
    practice_exists, practice_matches = _practice_matches(mode, city, locality, max_fee)

    base = (
        select(Doctor)
        .join(User, User.id == Doctor.user_id)
        .join(Specialty, Specialty.id == Doctor.specialty_id)
        .where(
            Doctor.verification_status == VerificationStatus.verified,
            User.is_active,
            practice_exists,
        )
    )
    if specialty:
        base = base.where(Specialty.slug == specialty)
    if gender:
        base = base.where(Doctor.gender == gender)
    if words:
        base = base.where(relevance > 0)

    # Exact, and one cheap query — so the UI can say "14 doctors" rather than "14 of
    # however many we happened to load".
    total = await db.scalar(select(func.count()).select_from(base.with_only_columns(Doctor.id).subquery()))

    # Order in SQL for everything the database can see. `best` and `soonest` need
    # availability, so they take relevance order here and are re-sorted below.
    ordered = base.add_columns(relevance.label("relevance"))
    if sort == "fee":
        cheapest = (
            select(func.min(Practice.fee))
            .where(Practice.doctor_id == Doctor.id, Practice.is_active)
            .scalar_subquery()
        )
        ordered = ordered.order_by(cheapest.asc(), Doctor.id)
    elif sort == "experience":
        ordered = ordered.order_by(Doctor.experience_years.desc(), Doctor.id)
    else:
        ordered = ordered.order_by(desc("relevance"), Doctor.id)

    rows = (await db.execute(ordered.options(*DOCTOR_OPTS).limit(CANDIDATE_POOL))).all()
    candidates = [(row[0], row[1]) for row in rows]
    if not candidates:
        return {"count": 0, "results": []}

    # Only the candidates' practices get slots generated (task P2-05).
    today = today_local()
    shown: dict[int, list[Practice]] = {
        d.id: [p for p in d.practices if practice_matches(p)] for d, _ in candidates
    }
    avail = await availability(db, [p for ps in shown.values() for p in ps], today, SEARCH_DAYS)
    stats = await stats_for(db, [d.id for d, _ in candidates])

    results = []
    for d, rel in candidates:
        practices = shown[d.id]
        if not practices:
            continue  # the EXISTS matched a practice that the predicate then rejected
        options = []
        for practice in practices:
            day, slots = first_open(avail.get(practice.id, {}))
            options.append(
                {
                    **practice_out(practice),
                    "next_day": iso(day),
                    "next_slots": [iso(slot.start) for slot in slots],
                }
            )
        soonest = min((o["next_slots"][0] for o in options if o["next_slots"]), default=None)
        if available_today and not (soonest and soonest[:10] == today.isoformat()):
            continue
        results.append(
            {
                **doctor_out(d, stats[d.id]),
                "practices": options,
                "next_available": soonest,
                "min_fee": min(p.fee for p in practices),
                "_rel": rel,
            }
        )

    def best_key(r):
        # Unchanged weighting. The defaults for a doctor with no history are
        # deliberately middling, so a newcomer is neither buried nor promoted.
        on_time = (r["on_time_pct"] or 70) / 100
        rating = (r["rating"] or 4.0) / 5
        soon = 1.0 if r["next_available"] else 0.4
        return -(r["_rel"] * 2 + on_time * 1.5 + rating + soon)

    if sort == "best":
        results.sort(key=best_key)
    elif sort == "soonest":
        # Doctors with nothing free sort last rather than first.
        results.sort(key=lambda r: r["next_available"] or "9999")
    # fee and experience are already ordered by SQL.

    for r in results:
        r.pop("_rel")

    # `available_today` is only knowable after slots are generated, so for that one
    # filter the count reflects what survived rather than the SQL total.
    count = len(results) if available_today else (total or 0)
    return {"count": count, "results": results[:limit]}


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
async def clinic_queue(practice_id: int, db: DB, request: Request, response: Response):
    """Waiting-room TV and QR check-in page. Token numbers only, never patient names.

    Cached for a few seconds and invalidated on every change to the queue (task
    P2-15). The TV polls this every 5 seconds per screen, and each call otherwise
    recomputed the whole queue state — fine for one clinic, thousands of queries a
    minute across a hundred.
    """
    today = today_local()
    cache_key = cache.queue_key(practice_id, today)

    cached = await cache.get_json(cache_key)
    if cached is not None:
        etag = cache.etag_for(cached)
        if request.headers.get("if-none-match") == etag:
            # The poller already has this exact state; no body needed.
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "no-cache"})
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Cache"] = "hit"
        return cached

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
    q = await queue_state(db, p, today)
    s = q.session
    payload = {
        "practice": practice_out(p),
        "doctor": {
            "id": p.doctor.id,
            "name": p.doctor.user.full_name,
            "specialty": p.doctor.specialty.name,
            "slug": p.doctor.slug,
        },
        "open": bool(s and s.started_at and not s.ended_at and not s.closed_at),
        "started": bool(s and s.started_at),
        "closed": bool(s and s.closed_at),
        "notice": s.notice if s else None,
        "delay_minutes": q.delay_minutes,
        "avg_consult_minutes": q.avg_consult_minutes,
        "now_serving": q.now_serving.token_no if q.now_serving else None,
        "next": [
            {
                "token": e.appointment.token_no,
                "eta": iso(e.eta),
                "here": e.appointment.status.value == "checked_in",
            }
            for e in q.waiting[:6]
        ],
        "waiting": len(q.waiting),
        "done": len(q.done),
    }

    await cache.set_json(cache_key, payload)
    etag = cache.etag_for(payload)
    if request.headers.get("if-none-match") == etag:
        # Also checked on the freshly computed response, not just the cached one, so a
        # conditional request still saves the payload when Redis is absent.
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "no-cache"})
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Cache"] = "miss"
    return payload
