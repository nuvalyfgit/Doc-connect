"""Server-side sessions, so a sign-in can actually be ended (tasks P0-14, P0-34).

The access token is still a JWT — cheap to verify — but it now carries a session id,
and every request checks that the session is still live. That is what makes logout,
"sign out everywhere", a password change and an admin suspension take effect
immediately instead of waiting out the token's lifetime.

Two clocks:
  * `expires_at` slides forward while the session is in use (idle timeout)
  * `absolute_expires_at` never moves, so no session lives for ever

The slide is throttled: re-writing the row on literally every request would double the
write load for no benefit, so `last_seen_at` only moves once per SESSION_TOUCH_INTERVAL.
"""

import secrets
from datetime import timedelta
from typing import TYPE_CHECKING, cast

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import UserSession
from app.services.clock import now_local

if TYPE_CHECKING:
    from sqlalchemy.engine import CursorResult

settings = get_settings()

# Don't rewrite the row on every single request.
SESSION_TOUCH_INTERVAL = timedelta(minutes=5)


def _new_id() -> str:
    return secrets.token_hex(16)


async def create(
    db: AsyncSession,
    user_id: int,
    portal: str,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> UserSession:
    now = now_local()
    session = UserSession(
        id=_new_id(),
        user_id=user_id,
        portal=portal,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(minutes=settings.session_idle_minutes),
        absolute_expires_at=now + timedelta(days=settings.session_absolute_days),
        ip=ip,
        user_agent=(user_agent or "")[:200] or None,
    )
    db.add(session)
    await db.flush()
    return session


async def get_live(db: AsyncSession, session_id: str, portal: str) -> UserSession | None:
    """The session if it may still be used, otherwise None."""
    s = await db.get(UserSession, session_id)
    if s is None or s.portal != portal or s.revoked_at is not None:
        return None
    now = now_local()
    if s.expires_at <= now or s.absolute_expires_at <= now:
        return None
    return s


async def touch(db: AsyncSession, session: UserSession) -> bool:
    """Slide the idle timeout. Returns True if the row was changed.

    Never past the absolute deadline: an active session still ends on time.
    """
    now = now_local()
    if now - session.last_seen_at < SESSION_TOUCH_INTERVAL:
        return False
    session.last_seen_at = now
    session.expires_at = min(
        now + timedelta(minutes=settings.session_idle_minutes),
        session.absolute_expires_at,
    )
    return True


async def revoke(db: AsyncSession, session_id: str, reason: str = "logout") -> None:
    s = await db.get(UserSession, session_id)
    if s and s.revoked_at is None:
        s.revoked_at = now_local()
        s.revoked_reason = reason


async def revoke_all(
    db: AsyncSession, user_id: int, reason: str = "logout_all", *, keep: str | None = None
) -> int:
    """End every session for a user. `keep` spares one — "sign out my other devices".

    Called on password change too: whoever stole the old credential loses access.
    """
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now_local(), revoked_reason=reason)
    )
    if keep:
        stmt = stmt.where(UserSession.id != keep)
    result = await db.execute(stmt)
    # UPDATE returns a CursorResult, which carries rowcount; Result does not.
    return cast("CursorResult", result).rowcount or 0


async def list_active(db: AsyncSession, user_id: int) -> list[UserSession]:
    now = now_local()
    return list(
        await db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                UserSession.absolute_expires_at > now,
            )
            .order_by(UserSession.last_seen_at.desc())
        )
    )


async def purge_expired(db: AsyncSession, older_than_days: int = 30) -> int:
    """Housekeeping: drop rows long past use. They are an access log of sorts, so this
    is deliberately conservative — the audit log is the real record."""
    from sqlalchemy import delete

    cutoff = now_local() - timedelta(days=older_than_days)
    result = await db.execute(delete(UserSession).where(UserSession.absolute_expires_at < cutoff))
    # DELETE returns a CursorResult, which carries rowcount; the base Result does not.
    return cast("CursorResult", result).rowcount or 0
