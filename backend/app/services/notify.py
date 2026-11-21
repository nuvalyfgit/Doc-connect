"""One place every patient-facing message goes through.

Today: an in-app inbox row. Next: the same call fans out to WhatsApp / SMS
(see docs/06). Callers never need to change.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Appointment, Notification

log = logging.getLogger("docconnect.notify")


async def notify(
    db: AsyncSession, user_id: int | None, kind: str, title: str, body: str = "", link: str | None = None
) -> None:
    if not user_id:
        return  # walk-ins without an account: the clinic tells them in person
    db.add(Notification(user_id=user_id, kind=kind, title=title[:160], body=body[:400], link=link))
    log.info("notify user=%s kind=%s title=%s", user_id, kind, title)


async def inbox(db: AsyncSession, user_id: int) -> dict:
    from app.serializers import iso

    rows = list(await db.scalars(
        select(Notification).where(Notification.user_id == user_id).order_by(Notification.id.desc()).limit(30)
    ))
    return {
        "unread": sum(1 for n in rows if not n.read_at),
        "items": [
            {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
             "read": bool(n.read_at), "created_at": iso(n.created_at)}
            for n in rows
        ],
    }


async def mark_all_read(db: AsyncSession, user_id: int) -> None:
    from app.services.clock import now_local

    for n in await db.scalars(select(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))):
        n.read_at = now_local()


async def visit_completed(db: AsyncSession, appt: Appointment, doctor_name: str) -> None:
    """Ask the patient how it went, once, when a visit is marked complete."""
    patient = appt.patient
    await notify(db, patient.user_id if patient else None, "review", f"How was your visit with {doctor_name}?",
                 "Rate your visit in one tap. It helps other patients choose.", f"/appointments/{appt.id}")
