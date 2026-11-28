"""Visit reminders: one the day before (within 24 hours) and one about 2 hours before.

Runs inside the API process every few minutes. Each reminder is sent once per
appointment (tracked on the appointment row). Bookings made at the last minute
skip the reminder they'd get straight after booking.

If the API ever runs on more than one instance, move this into a single
worker so reminders aren't sent twice.
"""

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models import Appointment, AppointmentStatus, Doctor
from app.services.clock import now_local
from app.services.notify import notify

log = logging.getLogger("docconnect.reminders")

DAY_BEFORE = timedelta(hours=24)
SOON = timedelta(hours=2)
INTERVAL_SECONDS = 300


def _when(a: Appointment, now) -> str:
    """Only called for appointments filtered on start_at IS NOT NULL."""
    assert a.start_at is not None, "reminders are only sent for scheduled appointments"
    t = a.start_at.strftime("%I:%M %p").lstrip("0")
    if a.start_at.date() == now.date():
        return f"today at {t}"
    if a.start_at.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {t}"
    return a.start_at.strftime("%a %d %b, ") + t


async def send_due_reminders(db) -> int:
    now = now_local()
    rows = list(
        await db.scalars(
            select(Appointment)
            .where(
                Appointment.status == AppointmentStatus.confirmed,
                Appointment.start_at.is_not(None),
                Appointment.start_at > now,
                Appointment.start_at <= now + DAY_BEFORE,
            )
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.doctor).selectinload(Doctor.user),
                selectinload(Appointment.practice),
            )
        )
    )
    sent = 0
    for a in rows:
        user_id = a.patient.user_id if a.patient else None
        if not user_id:
            continue
        doctor = a.doctor.user.full_name
        lead = a.start_at - (a.created_at or now)
        if a.start_at <= now + SOON:
            if not a.reminded_soon_at and lead > SOON:
                where = (
                    "Join from your visit page"
                    if a.mode.value == "video"
                    else "Check your live ETA before you leave"
                )
                await notify(
                    db,
                    user_id,
                    "reminder",
                    f"Your visit with {doctor} is {_when(a, now)}",
                    f"Token {a.token_no}. {where}.",
                    f"/appointments/{a.id}",
                )
                sent += 1
            a.reminded_soon_at = a.reminded_soon_at or now
            a.reminded_day_at = a.reminded_day_at or now  # no point sending the day-before one now
        elif not a.reminded_day_at:
            if lead > timedelta(hours=6):
                await notify(
                    db,
                    user_id,
                    "reminder",
                    f"Reminder: {doctor}, {_when(a, now)}",
                    f"Token {a.token_no}. Can't make it? Cancel from your visit page so someone else can take the slot.",
                    f"/appointments/{a.id}",
                )
                sent += 1
            a.reminded_day_at = now
    sent += await _facility_links(db, now)
    await db.commit()
    return sent


async def _facility_links(db, now) -> int:
    """Reception links: one reminder (a fresh link) at 48 hours, expired after 7 days."""
    from app.models import Workplace
    from app.services import verification as v

    # Task P2-11: the doctor behind each workplace was fetched one at a time inside the
    # loop. Loaded alongside the workplaces instead.
    n = 0
    for w in await db.scalars(
        select(Workplace)
        .where(Workplace.confirm_status == "sent")
        .options(
            selectinload(Workplace.clinic),
            selectinload(Workplace.doctor).selectinload(Doctor.user),
        )
    ):
        if w.confirm_expires_at and w.confirm_expires_at < now:
            w.confirm_status = "expired"
        elif (
            not w.confirm_reminded_at
            and w.confirm_sent_at
            and w.confirm_sent_at < now - v.LINK_REMIND
            and w.confirm_sends < v.MAX_SENDS
        ):
            d = w.doctor
            expires = w.confirm_expires_at
            await v.send_confirmation(db, w, d, d.user.full_name)
            w.confirm_expires_at, w.confirm_reminded_at = (
                expires,
                now,
            )  # the reminder keeps the original 7-day deadline
            n += 1
    return n


# The periodic loop that used to live here now lives in app/worker.py (task P1-13), so
# the API process no longer schedules background work and can run as many instances as
# it likes. This module keeps the logic; the worker decides when to call it.
