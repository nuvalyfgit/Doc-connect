"""Slot generation: weekly rules - leave blocks - live bookings - the past."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ACTIVE_STATUSES,
    Appointment,
    AppointmentStatus,
    Practice,
    QueueSession,
    ScheduleBlock,
    ScheduleRule,
)
from app.services.clock import now_local

# A slot that starts sooner than this is no longer offered.
BOOKING_LEAD = timedelta(minutes=10)
TAKEN_STATUSES = (*ACTIVE_STATUSES, AppointmentStatus.completed)


@dataclass
class Slot:
    start: datetime
    end: datetime
    token: int  # position of the slot in the day: slot 1 = token 1
    available: bool


def day_slots(practice: Practice, rules: list[ScheduleRule], day: date) -> list[tuple[datetime, datetime]]:
    step = timedelta(minutes=practice.slot_minutes)
    out: list[tuple[datetime, datetime]] = []
    for rule in sorted((r for r in rules if r.weekday == day.weekday()), key=lambda r: r.start_time):
        cur = datetime.combine(day, rule.start_time)
        end = datetime.combine(day, rule.end_time)
        while cur + step <= end:
            out.append((cur, cur + step))
            cur += step
    return out


def planned_start(rules: list[ScheduleRule], day: date) -> datetime | None:
    starts = [r.start_time for r in rules if r.weekday == day.weekday()]
    return datetime.combine(day, min(starts)) if starts else None


async def availability(
    db: AsyncSession, practices: list[Practice], start: date, days: int
) -> dict[int, dict[date, list[Slot]]]:
    """Slots for many practices over a date range, in three queries."""
    if not practices:
        return {}
    ids = [p.id for p in practices]
    range_start = datetime.combine(start, datetime.min.time())
    range_end = range_start + timedelta(days=days)

    rules_by: dict[int, list[ScheduleRule]] = defaultdict(list)
    for rule in await db.scalars(select(ScheduleRule).where(ScheduleRule.practice_id.in_(ids))):
        rules_by[rule.practice_id].append(rule)

    taken: dict[int, set[datetime]] = defaultdict(set)
    rows = await db.execute(
        select(Appointment.practice_id, Appointment.start_at).where(
            Appointment.practice_id.in_(ids),
            Appointment.start_at >= range_start,
            Appointment.start_at < range_end,
            Appointment.status.in_(TAKEN_STATUSES),
        )
    )
    for pid, st in rows:
        taken[pid].add(st)

    blocks_by: dict[int, list[ScheduleBlock]] = defaultdict(list)
    for b in await db.scalars(
        select(ScheduleBlock).where(
            ScheduleBlock.practice_id.in_(ids),
            ScheduleBlock.end_at > range_start,
            ScheduleBlock.start_at < range_end,
        )
    ):
        blocks_by[b.practice_id].append(b)

    closed = set(
        (
            await db.execute(
                select(QueueSession.practice_id, QueueSession.visit_date).where(
                    QueueSession.practice_id.in_(ids),
                    QueueSession.closed_at.is_not(None),
                    QueueSession.visit_date >= start,
                    QueueSession.visit_date < start + timedelta(days=days),
                )
            )
        ).all()
    )

    cutoff = now_local() + BOOKING_LEAD
    result: dict[int, dict[date, list[Slot]]] = {}
    for p in practices:
        per_day: dict[date, list[Slot]] = {}
        for i in range(days):
            day = start + timedelta(days=i)
            slots = []
            for idx, (s, e) in enumerate(day_slots(p, rules_by[p.id], day), start=1):
                blocked = any(b.start_at < e and b.end_at > s for b in blocks_by[p.id])
                if blocked:
                    continue
                ok = s >= cutoff and s not in taken[p.id] and (p.id, day) not in closed
                slots.append(Slot(s, e, idx, ok))
            per_day[day] = slots
        result[p.id] = per_day
    return result


def first_open(per_day: dict[date, list[Slot]], limit: int = 3) -> tuple[date | None, list[Slot]]:
    for day in sorted(per_day):
        open_slots = [s for s in per_day[day] if s.available]
        if open_slots:
            return day, open_slots[:limit]
    return None, []
