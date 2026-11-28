"""Live queue: who is being seen, who is next, and an honest ETA for everyone.

ETA model: walk the waiting line in order. Each person is seen no earlier than
their slot time and no earlier than the previous person finishes. Consult
length is the doctor's real median from recent visits, not the slot length.
"""

import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Appointment,
    AppointmentStatus,
    Practice,
    QueueSession,
    ScheduleRule,
)
from app.services.clock import now_local
from app.services.slots import planned_start

WAITING = (AppointmentStatus.confirmed, AppointmentStatus.checked_in)
NO_SHOW_GRACE = timedelta(minutes=15)  # a booked patient can be marked no-show this long after their slot
UNDO_WINDOW = timedelta(minutes=5)  # arrived / no-show marks can be undone for this long


@dataclass
class QueueEntry:
    appointment: Appointment
    position: int  # people ahead (0 = you're next)
    eta: datetime


@dataclass
class QueueState:
    practice_id: int
    visit_date: date
    session: QueueSession | None
    avg_consult_minutes: float
    planned_start: datetime | None
    delay_minutes: int
    now_serving: Appointment | None
    waiting: list[QueueEntry] = field(default_factory=list)
    done: list[Appointment] = field(default_factory=list)
    # Recent no-shows the doctor can still undo.
    undoable: list[Appointment] = field(default_factory=list)

    @property
    def notice_active(self) -> bool:
        return bool(self.session and self.session.paused_until)

    def entry_for(self, appointment_id: int) -> QueueEntry | None:
        return next((e for e in self.waiting if e.appointment.id == appointment_id), None)


async def avg_consult_minutes(db: AsyncSession, doctor_id: int, fallback: int) -> float:
    rows = await db.execute(
        select(Appointment.started_at, Appointment.completed_at)
        .where(
            Appointment.doctor_id == doctor_id,
            Appointment.status == AppointmentStatus.completed,
            Appointment.started_at.is_not(None),
            Appointment.completed_at.is_not(None),
        )
        .order_by(Appointment.completed_at.desc())
        .limit(20)
    )
    mins = [(c - s).total_seconds() / 60 for s, c in rows if c > s]
    if len(mins) < 3:
        return float(fallback)
    return round(max(3.0, statistics.median(mins)), 1)


def _order_key(a: Appointment):
    # Booked patients by slot time, walk-ins by arrival time.
    return a.start_at or a.created_at or datetime.max


async def queue_state(db: AsyncSession, practice: Practice, day: date) -> QueueState:
    appts = list(
        await db.scalars(
            select(Appointment)
            .where(Appointment.practice_id == practice.id, Appointment.visit_date == day)
            .options(selectinload(Appointment.patient))
        )
    )
    session = await db.scalar(
        select(QueueSession).where(QueueSession.practice_id == practice.id, QueueSession.visit_date == day)
    )
    rules = list(await db.scalars(select(ScheduleRule).where(ScheduleRule.practice_id == practice.id)))
    planned = planned_start(rules, day)
    avg = await avg_consult_minutes(db, practice.doctor_id, practice.slot_minutes)
    now = now_local()

    serving = next((a for a in appts if a.status == AppointmentStatus.in_consult), None)
    waiting = sorted((a for a in appts if a.status in WAITING), key=_order_key)
    done = sorted(
        (a for a in appts if a.status == AppointmentStatus.completed),
        key=lambda a: a.completed_at or datetime.min,
    )

    delay = 0
    if planned:
        if session and session.started_at:
            delay = int((session.started_at - planned).total_seconds() // 60)
        elif now > planned and day == now.date():
            delay = int((now - planned).total_seconds() // 60)
    delay = max(0, delay)

    step = timedelta(minutes=avg)
    if serving and serving.started_at:
        cursor = max(now, serving.started_at + step)
    elif session and session.started_at:
        cursor = now
    else:
        cursor = max(now, planned) if planned else now
    if day > now.date() and planned:
        cursor = planned
    # Doctor announced a delay: nobody is seen before they're back.
    if session and session.paused_until and session.paused_until > now:
        cursor = max(cursor, session.paused_until)
        delay = max(delay, int((session.paused_until - now).total_seconds() // 60))

    entries = []
    for i, a in enumerate(waiting):
        eta = max(cursor, a.start_at) if a.start_at else cursor
        entries.append(QueueEntry(a, i + (1 if serving else 0), eta))
        cursor = eta + step

    return QueueState(
        practice_id=practice.id,
        visit_date=day,
        session=session,
        avg_consult_minutes=avg,
        planned_start=planned,
        delay_minutes=delay,
        now_serving=serving,
        waiting=entries,
        done=done,
        undoable=[
            a for a in appts if a.status == AppointmentStatus.no_show and a.undo_until and a.undo_until > now
        ],
    )
