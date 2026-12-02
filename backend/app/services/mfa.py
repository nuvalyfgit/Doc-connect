"""TOTP second factor for administrators (task P0-28).

A `super_admin` can verify doctors, reopen a closed clinic day and read the whole audit
log, and a `clinic_admin` can read every patient at their clinic. A password alone is
not enough for either.

Standard TOTP (RFC 6238, 30-second steps, 6 digits), so any authenticator app works —
no SMS, which would reintroduce SIM-swap risk.

Replay: a code stays valid for its whole 30-second step, so a code seen once is
remembered until its window passes. Without that, a code shoulder-surfed or captured in
transit could be used again moments later.
"""

import hashlib
import hmac
import logging
import re
import secrets
import time

import bcrypt
import pyotp
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import RecoveryCode, Role, User
from app.services.clock import now_local

log = logging.getLogger("docconnect.mfa")
settings = get_settings()

DIGITS = 6
INTERVAL = 30
# One step either side, for clock drift between the phone and the server.
VALID_WINDOW = 1
RECOVERY_CODE_COUNT = 8
MFA_ROLES = {Role.super_admin, Role.clinic_admin}

# (user_id, code) -> expiry. In-process: single instance today, and Redis-backing this
# is folded into task P1-13.
_used: dict[tuple[int, str], float] = {}


def required_for(user: User) -> bool:
    return settings.admin_mfa_required and user.role in MFA_ROLES


def is_enrolled(user: User) -> bool:
    return bool(user.totp_secret and user.totp_enabled_at)


def new_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(user: User, secret: str) -> str:
    """otpauth:// URI for the authenticator app's QR code."""
    return pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL).provisioning_uri(
        name=user.email, issuer_name=settings.totp_issuer
    )


def _prune_used(now: float) -> None:
    for key, expiry in list(_used.items()):
        if expiry <= now:
            _used.pop(key, None)


def verify_totp(secret: str, code: str, user_id: int) -> bool:
    """One-time: a code that verifies is burned for the rest of its window."""
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != DIGITS:
        return False
    now = time.time()
    _prune_used(now)
    if (user_id, code) in _used:
        log.warning("replayed TOTP code refused for user %s", user_id)
        return False
    ok = pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL).verify(code, valid_window=VALID_WINDOW)
    if ok:
        # Hold it past the drift window, or it could be replayed into the next step.
        _used[(user_id, code)] = now + INTERVAL * (VALID_WINDOW + 2)
    return ok


# ---------------------------------------------------------------- recovery codes


# 10 lowercase hex characters once the dash and spaces are dropped: secrets.token_hex(5).
_RECOVERY_SHAPE = re.compile(r"^[0-9a-f]{10}$")
# bcrypt cost for recovery codes. Lower than a password's (12) on purpose: each code is
# 40 random bits, not a human-chosen word, so the work factor only has to make an
# offline search of a stolen table impractical -- at 10 that is months per code -- while
# checking a user's eight codes stays well under a second.
_RECOVERY_ROUNDS = 10


def _normalise(code: str) -> str:
    return (code or "").strip().lower().replace("-", "").replace(" ", "")


def _hash_code(raw: str) -> str:
    """Salted bcrypt, keyed to nothing (SEC-04).

    These used to be SHA-256 peppered with JWT_SECRET. That made rotating JWT_SECRET --
    the right response to a leak -- silently invalidate every administrator's recovery
    codes, so the first rotation after MFA enforcement would have locked out anyone who
    then lost their phone. A per-code salt needs no shared secret, so rotation no
    longer touches them.
    """
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt(rounds=_RECOVERY_ROUNDS)).decode()


def _legacy_hash(raw: str) -> str:
    """The pre-SEC-04 scheme, honoured only so a code issued under it keeps working.
    None should exist -- there was no enrolment screen -- but an administrator could
    have enrolled through the API by hand, and failing them would be a lockout."""
    return hashlib.sha256(f"recovery:{raw}:{settings.jwt_secret}".encode()).hexdigest()


def _matches(raw: str, stored: str) -> bool:
    if stored.startswith("$2"):  # bcrypt
        try:
            return bcrypt.checkpw(raw.encode(), stored.encode())
        except ValueError:
            return False
    return hmac.compare_digest(stored, _legacy_hash(raw))


def _format(raw: str) -> str:
    return f"{raw[:5]}-{raw[5:]}"


async def issue_recovery_codes(db: AsyncSession, user: User) -> list[str]:
    """Replace any existing codes and return the new ones in clear text.

    This is the only time they can be read: only hashes are stored.
    """
    for old in await db.scalars(select(RecoveryCode).where(RecoveryCode.user_id == user.id)):
        await db.delete(old)
    plain: list[str] = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = secrets.token_hex(5)  # 10 hex chars
        plain.append(_format(raw))
        db.add(RecoveryCode(user_id=user.id, code_hash=_hash_code(raw)))
    await db.flush()
    return plain


async def consume_recovery_code(db: AsyncSession, user: User, code: str) -> bool:
    """Spend one code. Single use — marked, never deleted, so the audit trail keeps it.

    Salted hashes cannot be looked up, so this checks the user's unused codes in turn
    (at most eight). Anything not shaped like a recovery code is turned away before any
    hashing, which keeps a mistyped six-digit authenticator code from costing eight
    bcrypt checks.
    """
    raw = _normalise(code)
    if not _RECOVERY_SHAPE.match(raw):
        return False
    rows = await db.scalars(
        select(RecoveryCode).where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None))
    )
    for row in rows:
        if _matches(raw, row.code_hash):
            row.used_at = now_local()
            return True
    return False


async def remaining_recovery_codes(db: AsyncSession, user_id: int) -> int:
    from sqlalchemy import func

    return (
        await db.scalar(
            select(func.count(RecoveryCode.id)).where(
                RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None)
            )
        )
        or 0
    )


async def check_second_factor(db: AsyncSession, user: User, code: str) -> bool:
    """A TOTP code, or a recovery code. Caller handles the audit entry."""
    if user.totp_secret and verify_totp(user.totp_secret, code, user.id):
        return True
    return await consume_recovery_code(db, user, code)
