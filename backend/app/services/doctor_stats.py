"""Trust signals computed from real visits, not opinions alone.

Everything here is aggregated by the database (task P2-04). This used to load one row
per completed appointment for every doctor in a search result and reduce them in
Python, so a popular doctor made every search that matched them slower. Now the work is
a GROUP BY and the result is a handful of rows however many visits there are.
"""

from dataclasses import dataclass

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Appointment, AppointmentStatus, Review

ON_TIME_GRACE_MIN = 15
# Below this many timed visits a percentage says more about luck than punctuality, so
# none is shown at all.
MIN_TIMED_VISITS = 3


@dataclass
class DoctorStats:
    rating: float | None = None
    review_count: int = 0
    on_time_pct: int | None = None  # % of booked visits started within 15 min of slot
    patients_seen: int = 0


async def stats_for(db: AsyncSession, doctor_ids: list[int]) -> dict[int, DoctorStats]:
    out = {d: DoctorStats() for d in doctor_ids}
    if not doctor_ids:
        return out

    for did, avg, cnt in await db.execute(
        select(Review.doctor_id, func.avg(Review.rating), func.count(Review.id))
        .where(Review.doctor_id.in_(doctor_ids))
        .group_by(Review.doctor_id)
    ):
        out[did].rating = round(float(avg), 1)
        out[did].review_count = cnt

    # minutes_late is written when a visit completes, so punctuality is a sum over an
    # integer column here rather than datetime arithmetic — which keeps this one query
    # identical on PostgreSQL and on SQLite.
    on_time = func.sum(case((Appointment.minutes_late <= ON_TIME_GRACE_MIN, 1), else_=0))
    timed = func.count(Appointment.minutes_late)

    rows = await db.execute(
        select(
            Appointment.doctor_id,
            func.count(Appointment.id),
            timed,
            on_time,
        )
        .where(
            Appointment.doctor_id.in_(doctor_ids),
            Appointment.status == AppointmentStatus.completed,
        )
        .group_by(Appointment.doctor_id)
    )
    for did, seen, timed_count, on_time_count in rows:
        stats = out[did]
        stats.patients_seen = seen or 0
        if (timed_count or 0) >= MIN_TIMED_VISITS:
            stats.on_time_pct = round(100 * (on_time_count or 0) / timed_count)
    return out
