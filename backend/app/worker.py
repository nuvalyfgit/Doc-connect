"""Background worker (task P1-13).

    python -m app.worker

The outbox delivery loop and the visit-reminder sweep used to run inside the FastAPI
lifespan. That capped the whole application at a single instance: a second API process
meant two outbox loops double-delivering to the EMR and two reminder sweeps sending
every patient their reminder twice. No horizontal scaling, and no zero-downtime deploys,
because the two overlap during a rollover.

Moving them here separates the two concerns:

  * the API can run as many instances as it likes, and is purely request/response
  * this process owns the periodic work

Safety when more than one worker is running:

  * the outbox claims rows with `FOR UPDATE SKIP LOCKED` (task P1-14), so workers share
    the backlog rather than duplicating it — correct with any number of workers
  * the reminder sweep is NOT safe to run twice in parallel. It reads appointments whose
    reminder flag is unset, sends, then sets the flag; two sweeps can interleave between
    the read and the write and send twice. It is therefore wrapped in a PostgreSQL
    advisory lock, so whichever worker holds the lock does the sweep and the others skip
    that tick. Cheap, needs no extra infrastructure, and releases automatically if a
    worker dies.

`arq` is named in docs/design/05-tech-stack.md and would be the right home for retries and
scheduling once there is more than periodic work. This deliberately does not add that
dependency yet: the two jobs here are simple loops, and a plain asyncio process with an
advisory lock is less to operate and to reason about. The migration path is unchanged —
these functions become arq tasks when something needs fan-out or a job queue.
"""

import asyncio
import contextlib
import logging
import signal
import sys

from sqlalchemy import text

from app.config import get_settings
from app.db import SessionLocal, engine
from app.services.clock import now_local

log = logging.getLogger("docconnect.worker")
settings = get_settings()

# Arbitrary but fixed: the key identifies "the reminder sweep", nothing else.
REMINDER_LOCK_KEY = 0x0D0C_2E31

_shutdown = asyncio.Event()


async def _try_advisory_lock(db, key: int) -> bool:
    """Session-scoped try-lock. False means another worker holds it; never blocks.

    pg_try_advisory_lock rather than pg_advisory_lock: a tick that cannot get the lock
    should be skipped, not queued up behind the holder.
    """
    if db.get_bind().dialect.name != "postgresql":
        return True  # single-process development
    return bool(await db.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}))


async def _release_advisory_lock(db, key: int) -> None:
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})


async def outbox_worker() -> None:
    """Deliver pending outbox events. Safe to run in parallel with other workers."""
    from app.services.outbox import INTERVAL_SECONDS, deliver_due

    log.info("outbox worker started (interval %ss)", INTERVAL_SECONDS)
    while not _shutdown.is_set():
        try:
            async with SessionLocal() as db:
                sent = await deliver_due(db)
                if sent:
                    log.info("outbox: processed %s event(s)", sent)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("outbox run failed")
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(_shutdown.wait(), timeout=INTERVAL_SECONDS)


async def reminder_worker() -> None:
    """Send due visit reminders. Only one worker does the sweep per tick."""
    from app.services.reminders import INTERVAL_SECONDS, send_due_reminders

    log.info("reminder worker started (interval %ss)", INTERVAL_SECONDS)
    while not _shutdown.is_set():
        try:
            async with SessionLocal() as db:
                if await _try_advisory_lock(db, REMINDER_LOCK_KEY):
                    try:
                        n = await send_due_reminders(db)
                        if n:
                            log.info("reminders: sent %s", n)
                    finally:
                        await _release_advisory_lock(db, REMINDER_LOCK_KEY)
                else:
                    log.debug("reminder sweep skipped: another worker holds the lock")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("reminder run failed")
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(_shutdown.wait(), timeout=INTERVAL_SECONDS)


async def session_cleanup_worker() -> None:
    """Drop long-expired session rows once a day (housekeeping for task P0-14)."""
    from app.services import sessions

    while not _shutdown.is_set():
        try:
            async with SessionLocal() as db:
                if await _try_advisory_lock(db, REMINDER_LOCK_KEY + 1):
                    try:
                        removed = await sessions.purge_expired(db)
                        await db.commit()
                        if removed:
                            log.info("purged %s expired session row(s)", removed)
                    finally:
                        await _release_advisory_lock(db, REMINDER_LOCK_KEY + 1)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("session cleanup failed")
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(_shutdown.wait(), timeout=60 * 60 * 24)


def _install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    """SIGTERM is what a container runtime sends on `docker stop` and on a rolling
    deploy. Setting the event lets the current pass finish instead of being killed
    mid-delivery."""

    def request_stop(signame: str) -> None:
        log.info("%s received, finishing the current pass then exiting", signame)
        _shutdown.set()

    for signame in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, signame, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, request_stop, signame)
        except NotImplementedError:  # Windows
            signal.signal(sig, lambda *_s, _n=signame: request_stop(_n))


async def main() -> None:
    # Same structured logging and error tracking as the API (tasks P1-17, P1-18), so a
    # failed EMR delivery is as traceable as a failed request.
    from app.observability import configure_logging, init_sentry

    configure_logging()
    init_sentry()
    _install_signal_handlers(asyncio.get_running_loop())

    log.info(
        "worker starting: env=%s reminders=%s outbox_interval=%ss",
        settings.env,
        settings.reminders_enabled,
        __import__("app.services.outbox", fromlist=["INTERVAL_SECONDS"]).INTERVAL_SECONDS,
    )

    jobs = [asyncio.create_task(outbox_worker(), name="outbox")]
    if settings.reminders_enabled:
        jobs.append(asyncio.create_task(reminder_worker(), name="reminders"))
    jobs.append(asyncio.create_task(session_cleanup_worker(), name="sessions"))

    await _shutdown.wait()
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)
    await engine.dispose()
    log.info("worker stopped cleanly at %s", now_local().isoformat())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
