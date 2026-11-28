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
from app.models import OutboxEvent
from app.services import consent
from app.services.clock import now_local

log = logging.getLogger("docconnect.outbox")
settings = get_settings()

BACKOFF = [
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=6),
]
INTERVAL_SECONDS = 30

# Hard ceiling on one delivery. Each event is claimed and settled in a transaction of
# its own (see deliver_due), and that transaction sits idle in PostgreSQL while the POST
# is in flight. The engine has PostgreSQL kill any transaction idle for longer than
# idle_in_transaction_session_timeout -- four times the statement timeout, 60s by
# default (db.py) -- so one request must always finish well inside that. httpx's own
# timeout is per phase (connect, write, read, pool), which does not bound a request on
# its own; this does.
DELIVERY_TIMEOUT_SECONDS = 20


async def emit(
    db: AsyncSession, event_type: str, aggregate_id: int, payload: dict, user_id: int | None = None
) -> None:
    db.add(
        OutboxEvent(
            event_type=event_type,
            aggregate_id=str(aggregate_id),
            payload=payload,
            user_id=user_id,
            idempotency_key=uuid.uuid4().hex,
            status="pending",
            next_attempt_at=now_local(),
        )
    )


async def _deliver_emr(db: AsyncSession, e: OutboxEvent) -> tuple[str, str | None]:
    """Returns (status, note). Raises to trigger a retry."""
    if not settings.emr_webhook_url:
        return "skipped", "EMR not connected"
    if e.user_id and not await consent.has(db, e.user_id, "emr_sync"):
        return "skipped", "Patient hasn't consented to EMR sync"
    body = json.dumps(
        {
            "event": e.event_type,
            "id": e.idempotency_key,
            "aggregate_id": e.aggregate_id,
            "occurred_at": e.created_at.isoformat(),
            "data": e.payload,
        },
        separators=(",", ":"),
    )
    sig = hmac.new(settings.emr_webhook_secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    async with httpx.AsyncClient(timeout=10) as c:
        r = await asyncio.wait_for(
            c.post(
                settings.emr_webhook_url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-DocConnect-Event": e.event_type,
                    "Idempotency-Key": e.idempotency_key,
                    "X-DocConnect-Signature": f"sha256={sig}",
                },
            ),
            DELIVERY_TIMEOUT_SECONDS,
        )
    if r.status_code >= 300:
        raise RuntimeError(f"EMR answered {r.status_code}")
    return "sent", None


async def claim_due(db: AsyncSession, limit: int = 50) -> list[OutboxEvent]:
    """Take ownership of up to `limit` due events (task P1-14).

    `FOR UPDATE SKIP LOCKED` is what makes more than one worker safe. Without it, two
    workers running the same query both selected the same rows and both POSTed them —
    duplicate clinical data to the EMR, and a lost update race on `attempts`.
    SKIP LOCKED makes each worker step over rows another already holds, so they share
    the backlog instead of fighting over it.

    The lock lives until the caller's transaction ends, so delivery and the status
    write have to happen inside it — which is exactly what deliver_due does.

    SQLite has no row locking and the test suite is single-threaded, so the clause is
    only added on PostgreSQL.
    """
    stmt = (
        select(OutboxEvent)
        .where(OutboxEvent.status == "pending", OutboxEvent.next_attempt_at <= now_local())
        .order_by(OutboxEvent.id)
        .limit(limit)
    )
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    return list(await db.scalars(stmt))


async def deliver_due(db: AsyncSession, limit: int = 50) -> int:
    """Deliver up to `limit` due events, one event per transaction. Returns how many
    were attempted.

    One per transaction, not one batch per transaction. Claiming a batch of 50 and
    committing once at the end held a single transaction open across up to 50 POSTs,
    with no statement in between for an event that has no user to check consent for --
    a walk-in without an account, for instance. PostgreSQL terminates a transaction
    idle for longer than idle_in_transaction_session_timeout (60s by default), so a slow
    or black-holed receiver got the connection killed mid-batch: the commit failed,
    every attempts/next_attempt_at/status change in the batch was lost with it, and the
    same rows were claimed and POSTed again 30s later with their attempt counts still
    at zero. Backoff and the `dead` cutoff never applied, events the receiver had
    already accepted were sent again on every tick, and a merely slow receiver meant
    the backlog never drained at all.

    Now each transaction spans exactly one delivery, bounded by
    DELIVERY_TIMEOUT_SECONDS. The row lock from claim_due is still held across the POST
    and the status write, so more than one worker stays safe: SKIP LOCKED steps over
    the row another worker is delivering.
    """
    attempted = 0
    for _ in range(limit):
        claimed = await claim_due(db, 1)
        if not claimed:
            break
        e = claimed[0]
        e.attempts += 1
        try:
            e.status, e.last_error = await _deliver_emr(db, e)
            e.sent_at = now_local()
        except Exception as ex:  # receiver down, timeout, bad answer: retry later
            # A timeout's str() is empty, which would leave nothing to diagnose.
            e.last_error = (str(ex) or type(ex).__name__)[:300]
            if e.attempts > len(BACKOFF):
                e.status = "dead"
                log.error("outbox event %s gave up after %s tries: %s", e.id, e.attempts, e.last_error)
            else:
                e.next_attempt_at = now_local() + BACKOFF[e.attempts - 1]
        # Settles this event and releases its row lock before the next one is claimed.
        await db.commit()
        attempted += 1
    return attempted


async def replay_dead(db: AsyncSession, event_ids: list[int] | None = None) -> int:
    """Put dead events back in the queue (task P1-16).

    An event reaches `dead` after exhausting its backoff, which usually means the
    receiver was down for hours rather than that the event was bad. Once it is healthy
    again someone has to be able to say "try those again" without hand-editing rows,
    especially now that `audit_log` is append-only and operators are not in the habit
    of running UPDATEs.

    Attempts reset to zero so the full backoff schedule is available again.
    """
    stmt = select(OutboxEvent).where(OutboxEvent.status == "dead")
    if event_ids:
        stmt = stmt.where(OutboxEvent.id.in_(event_ids))
    revived = 0
    for e in await db.scalars(stmt):
        e.status = "pending"
        e.attempts = 0
        e.next_attempt_at = now_local()
        e.last_error = None
        revived += 1
    await db.commit()
    log.info("replayed %s dead outbox event(s)", revived)
    return revived


# The periodic loop that used to live here now lives in app/worker.py (task P1-13), so
# the API process no longer schedules background work and can run as many instances as
# it likes. This module keeps the logic; the worker decides when to call it.
