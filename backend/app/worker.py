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
from collections.abc import AsyncIterator

from sqlalchemy import text

from app.config import get_settings
from app.db import SessionLocal, engine
from app.services.clock import now_local

log = logging.getLogger("docconnect.worker")
settings = get_settings()

# Arbitrary but fixed: the key identifies "the reminder sweep", nothing else.
REMINDER_LOCK_KEY = 0x0D0C_2E31

_shutdown = asyncio.Event()


@contextlib.asynccontextmanager
async def _advisory_lock(key: int) -> AsyncIterator[bool]:
    """Hold a session-scoped advisory lock for the body, on a connection of its own.

    Yields True when this process took the lock and False when another worker holds it.
    Never blocks: `pg_try_advisory_lock` rather than `pg_advisory_lock`, because a tick
    that cannot get the lock should be skipped, not queued up behind the holder.

    The dedicated connection is the whole point. A PostgreSQL advisory *session* lock
    belongs to one backend connection, and `Session.commit()` hands the ORM session's
    connection back to the pool. Taking the lock on the session and releasing it after a
    sweep that commits therefore ran the unlock on whatever connection the next
    statement happened to check out, which PostgreSQL answered with

        WARNING:  you don't own a lock of type ExclusiveLock

    The unlock did nothing and the real lock stayed held on the first connection, its
    count climbing each time a tick landed back on that connection (session locks are
    re-entrant), until pool_recycle closed it 30 minutes later. Meanwhile any tick -- or
    any second worker -- that checked out a different connection was refused and
    skipped the sweep, logged at DEBUG only. Each warning in the production log, every
    five minutes to match reminders.INTERVAL_SECONDS, was a tick on which the sweep had
    in fact run; the damage was the leak and the silent skips, not a stopped sweep.
    Running both statements on one checked-out connection is what makes the pair line up.

    AUTOCOMMIT so the connection never sits idle in a transaction: the engine sets
    `idle_in_transaction_session_timeout` to four times the statement timeout (60s by
    default), and a sweep slower than that would otherwise have this connection killed
    underneath it -- dropping the lock while the body still believed it held it.
    """
    if engine.dialect.name != "postgresql":
        yield True  # single-process development; nothing to coordinate with
        return

    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        got = bool(await conn.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}))
        try:
            yield got
        finally:
            if got:
                # A session lock outlives its transaction, and this connection returns
                # to the pool rather than being closed, so nothing releases it for us.
                try:
                    await conn.scalar(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
                except Exception:
                    # A connection that died has already dropped the lock server-side.
                    # Anything else must not mask an exception from the body.
                    log.warning("could not release advisory lock %s", key, exc_info=True)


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
            async with _advisory_lock(REMINDER_LOCK_KEY) as got, SessionLocal() as db:
                if got:
                    n = await send_due_reminders(db)
                    if n:
                        log.info("reminders: sent %s", n)
                else:
                    log.debug("reminder sweep skipped: another worker holds the lock")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("reminder run failed")
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(_shutdown.wait(), timeout=INTERVAL_SECONDS)


async def session_cleanup_worker() -> None:
    """Once a day: drop long-expired session rows (P0-14), and email verification codes
    more than a day old -- a pending sign-up's row holds a password hash."""
    from app.services import email_codes, sessions

    while not _shutdown.is_set():
        try:
            async with _advisory_lock(REMINDER_LOCK_KEY + 1) as got, SessionLocal() as db:
                if got:
                    removed = await sessions.purge_expired(db)
                    codes = await email_codes.purge_old(db)
                    await db.commit()
                    if removed:
                        log.info("purged %s expired session row(s)", removed)
                    if codes:
                        log.info("purged %s old email verification code(s)", codes)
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
    # The same production gate the API runs at import (SEC-08). It was API-only, which
    # was safe only while both read one environment: the worker is the process that
    # actually signs EMR webhooks and talks to the database on a timer, so a setting
    # that diverged on its service alone would have gone unchecked. After logging is
    # configured so the refusal is logged; before any job starts so nothing runs.
    from app.startup_checks import check_production_config

    check_production_config(settings)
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
