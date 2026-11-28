"""Mobile one-time codes, shared by the doctor and patient sign-in.

6 digits, valid 5 minutes, 3 tries per code, resend after 30 seconds,
at most 5 codes an hour per number. Only a hash of the code is stored.
No SMS provider yet: with OTP_DEV_ECHO on, the code comes back in the API
response so the flow can be tested.
"""

import hashlib
import re
import secrets
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import OtpChallenge, User
from app.services.clock import now_local

settings = get_settings()

OTP_TTL = timedelta(minutes=5)
OTP_RESEND_AFTER = timedelta(seconds=30)
OTP_MAX_ATTEMPTS = 3
OTP_MAX_PER_HOUR = 5


def normalise_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise HTTPException(422, "Enter a 10-digit Indian mobile number")
    return "+91" + digits


def _hash(phone: str, code: str) -> str:
    return hashlib.sha256(f"{phone}:{code}:{settings.jwt_secret}".encode()).hexdigest()


def mask(phone: str) -> str:
    return f"+91 ******{phone[-4:]}"


async def user_by_phone(db: AsyncSession, phone: str) -> User | None:
    last10 = phone[-10:]
    return await db.scalar(
        select(User)
        .where(or_(User.phone == phone, User.phone == last10, User.phone == "91" + last10))
        .order_by(User.id)
    )


async def send_code(db: AsyncSession, phone: str, purpose: str) -> dict:
    now = now_local()
    recent = list(
        await db.scalars(
            select(OtpChallenge)
            .where(OtpChallenge.phone == phone, OtpChallenge.created_at > now - timedelta(hours=1))
            .order_by(OtpChallenge.created_at.desc())
        )
    )
    if recent and recent[0].created_at > now - OTP_RESEND_AFTER:
        wait = int((recent[0].created_at + OTP_RESEND_AFTER - now).total_seconds()) + 1
        raise HTTPException(429, f"Please wait {wait} seconds before asking for a new code")
    if len(recent) >= OTP_MAX_PER_HOUR:
        raise HTTPException(429, "Too many codes requested for this number. Try again in an hour.")

    code = f"{secrets.randbelow(10**6):06d}"
    db.add(OtpChallenge(phone=phone, purpose=purpose, code_hash=_hash(phone, code), expires_at=now + OTP_TTL))
    await db.commit()
    out = {
        "sent_to": mask(phone),
        "resend_in": int(OTP_RESEND_AFTER.total_seconds()),
        "expires_in": int(OTP_TTL.total_seconds()),
    }
    if settings.otp_dev_echo:
        out["dev_code"] = code
    return out


async def check_code(db: AsyncSession, phone: str, code: str, consume: bool = True) -> None:
    """Raises if the code is wrong or expired. consume=False checks without using it up."""
    now = now_local()
    ch = await db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.phone == phone, OtpChallenge.consumed_at.is_(None))
        .order_by(OtpChallenge.created_at.desc())
    )
    if not ch or ch.expires_at < now:
        raise HTTPException(410, "This code has expired. Ask for a new one.")
    if ch.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(429, "Too many wrong tries. Ask for a new code.")
    if not secrets.compare_digest(ch.code_hash, _hash(phone, code)):
        ch.attempts += 1
        await db.commit()
        left = OTP_MAX_ATTEMPTS - ch.attempts
        raise HTTPException(
            401,
            f"Wrong code. {left} {'try' if left == 1 else 'tries'} left."
            if left
            else "Wrong code. Ask for a new one.",
        )
    if consume:
        ch.consumed_at = now
