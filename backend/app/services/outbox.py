"""Transactional outbox.

Business code calls emit() inside the same database transaction as the change,
so an event exists if and only if the change was saved. A background loop
delivers pending events and retries with backoff; nothing is lost if the API
restarts or the receiver is down.

Today the only receiver is the NuvaLyf EMR webhook (patient and visit events).
WhatsApp / SMS delivery will be another handler here.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import SessionLocal
from app.models import OutboxEvent
from app.services import consent
from app.services.clock import now_local

log = logging.getLogger("docconnect.outbox")
settings = get_settings()

BACKOFF = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6)]
INTERVAL_SECONDS = 30


async def emit(db: AsyncSession, event_type: str, aggregate_id: int, payload: dict, user_id: int | None = None) -> None:
    db.add(OutboxEvent(event_type=event_type, aggregate_id=str(aggregate_id), payload=payload, user_id=user_id,
                       idempotency_key=uuid.uuid4().hex, status="pending", next_attempt_at=now_local()))


async def _deliver_emr(db: AsyncSession, e: OutboxEvent) -> tuple[str, str | None]:
    """Returns (status, note). Raises to trigger a retry."""
    if not settings.emr_webhook_url:
        return "skipped", "EMR not connected"
    if e.user_id and not await consent.has(db, e.user_id, "emr_sync"):
        return "skipped", "Patient hasn't consented to EMR sync"
    body = json.dumps({"event": e.event_type, "id": e.idempotency_key, "aggregate_id": e.aggregate_id,
                       "occurred_at": e.created_at.isoformat(), "data": e.payload}, separators=(",", ":"))
    sig = hmac.new(settings.emr_webhook_secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(settings.emr_webhook_url, content=body, headers={
            "Content-Type": "application/json", "X-DocConnect-Event": e.event_type,
            "Idempotency-Key": e.idempotency_key, "X-DocConnect-Signature": f"sha256={sig}"})
    if r.status_code >= 300:
        raise RuntimeError(f"EMR answered {r.status_code}")
    return "sent", None


async def deliver_due(db: AsyncSession, limit: int = 50) -> int:
    now = now_local()
    events = list(await db.scalars(
        select(OutboxEvent).where(OutboxEvent.status == "pending", OutboxEvent.next_attempt_at <= now)
        .order_by(OutboxEvent.id).limit(limit)
    ))
    for e in events:
        e.attempts += 1
        try:
            e.status, e.last_error = await _deliver_emr(db, e)
            e.sent_at = now_local()
        except Exception as ex:  # receiver down, timeout, bad answer: retry later
            e.last_error = str(ex)[:300]
            if e.attempts > len(BACKOFF):
                e.status = "dead"
                log.error("outbox event %s gave up after %s tries: %s", e.id, e.attempts, e.last_error)
            else:
                e.next_attempt_at = now_local() + BACKOFF[e.attempts - 1]
    await db.commit()
    return len(events)


async def outbox_loop() -> None:
    while True:
        try:
            async with SessionLocal() as db:
                await deliver_due(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("outbox run failed")
        await asyncio.sleep(INTERVAL_SECONDS)
