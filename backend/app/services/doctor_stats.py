"""Trust signals computed from real visits, not opinions alone."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Appointment, AppointmentStatus, Review

ON_TIME_GRACE_MIN = 15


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

    rows = await db.execute(
        select(Appointment.doctor_id, Appointment.start_at, Appointment.started_at).where(
            Appointment.doctor_id.in_(doctor_ids),
            Appointment.status == AppointmentStatus.completed,
        )
    )
    timed: dict[int, list[bool]] = {}
    for did, start_at, started_at in rows:
        out[did].patients_seen += 1
        if start_at and started_at:
            late = (started_at - start_at).total_seconds() / 60
            timed.setdefault(did, []).append(late <= ON_TIME_GRACE_MIN)
    for did, flags in timed.items():
        if len(flags) >= 3:
            out[did].on_time_pct = round(100 * sum(flags) / len(flags))
    return out
