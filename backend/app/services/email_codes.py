"""Email verification codes: proving a person owns the address on their account.

Nobody reaches the patient or doctor portal until their email address has been proved
with one of these. Two ways in use them (models.EmailCode has the detail):

* sign-up -- the account is created only when the code is entered;
* sign-in to an existing account whose address was never proved -- the correct
  password gets a code instead of a session, once, and never again after that.

Each code is tied to a random token that only the page that asked for it holds, so a
code is checked against that one sign-up or sign-in and nothing else. Both are stored
only as hashes. 6 digits, valid 10 minutes, 5 tries each, a new code at most once a
minute, and at most 5 emails an hour to any one address -- which also keeps a burst of
sign-ups inside a Gmail account's daily sending limit.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import EmailCode
from app.services import mailer
from app.services.clock import now_local

log = logging.getLogger("docconnect.email_codes")
settings = get_settings()

CODE_TTL = timedelta(minutes=10)
RESEND_AFTER = timedelta(seconds=60)
MAX_ATTEMPTS = 5
MAX_SENDS_PER_HOUR = 5
# A pending sign-up can be finished (with a fresh code) for this long after it started.
PENDING_LIFETIME = timedelta(hours=1)


def mask(email: str) -> str:
    """'wasiq@gmail.com' -> 'w***q@gmail.com': enough to recognise, not to harvest."""
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        return f"{local[:1]}***@{domain}"
    return f"{local[0]}***{local[-1]}@{domain}"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _code_hash(token_hash: str, code: str) -> str:
    return hmac.new(
        settings.jwt_secret.encode(), f"email-code:{token_hash}:{code}".encode(), hashlib.sha256
    ).hexdigest()


def _message(code: str, purpose: str) -> tuple[str, str, str]:
    why = (
        "to finish creating your account"
        if purpose == "signup"
        else "to confirm your email address and finish signing in"
    )
    subject = "Your DocConnect verification code"
    text = (
        f"Your NuvaLyf DocConnect verification code is:\n\n"
        f"    {code}\n\n"
        f"Enter it {why}. It expires in {int(CODE_TTL.total_seconds() // 60)} minutes.\n\n"
        "If you did not ask for this, you can ignore this email: nobody can get in "
        "without the code.\n\n"
        "NuvaLyf DocConnect\n"
    )
    html = (
        '<div style="font-family:Arial,Helvetica,sans-serif;max-width:480px;margin:0 auto;'
        'padding:24px;color:#18181b">'
        '<p style="font-size:16px;margin:0 0 16px">Your NuvaLyf DocConnect verification code is:</p>'
        f'<p style="font-size:32px;font-weight:700;letter-spacing:8px;margin:0 0 16px">{code}</p>'
        f'<p style="font-size:14px;color:#52525b;margin:0 0 16px">Enter it {why}. '
        f"It expires in {int(CODE_TTL.total_seconds() // 60)} minutes.</p>"
        '<p style="font-size:13px;color:#71717a;margin:0">If you did not ask for this, you can '
        "ignore this email: nobody can get in without the code.</p></div>"
    )
    return subject, text, html


async def _sends_last_hour(db: AsyncSession, email: str) -> int:
    since = now_local() - timedelta(hours=1)
    rows = await db.scalars(
        select(EmailCode.sends).where(EmailCode.email == email, EmailCode.last_sent_at > since)
    )
    return sum(rows)


async def _deliver(email: str, code: str, purpose: str) -> str | None:
    """Email the code. Returns the code itself only in development with no SMTP set,
    so it can be shown on screen; otherwise None, or an HTTPException a person can read.
    """
    s = get_settings()
    if s.email_configured:
        subject, text, html = _message(code, purpose)
        try:
            await mailer.send(email, subject, text, html)
        except mailer.MailFailed as e:
            log.error("verification email to %s failed: %s", mask(email), e)
            raise HTTPException(
                503, "We couldn't send the email just now. Please try again in a minute."
            ) from None
        return None
    if s.otp_dev_echo:  # development only: startup_checks refuses it anywhere real
        log.warning("SMTP is not configured; showing the verification code on screen (development)")
        return code
    log.error("SMTP is not configured, so a verification code could not be sent to %s", mask(email))
    raise HTTPException(
        503,
        "Email isn't set up on this server yet, so new addresses can't be verified. Please try again later.",
    )


def _out(token: str, email: str, dev_code: str | None) -> dict:
    out = {
        "verification_required": True,
        "verification_token": token,
        "sent_to": mask(email),
        "resend_in": int(RESEND_AFTER.total_seconds()),
        "expires_in": int(CODE_TTL.total_seconds()),
    }
    if dev_code:
        out["dev_code"] = dev_code
    return out


async def start(
    db: AsyncSession,
    *,
    email: str,
    portal: str,
    purpose: str,
    user_id: int | None = None,
    payload: dict | None = None,
) -> dict:
    """Send a code for a new sign-up or an unverified sign-in. Returns what the page
    needs to ask for it. Nothing is stored if the email cannot be sent."""
    email = email.strip().lower()
    if await _sends_last_hour(db, email) >= MAX_SENDS_PER_HOUR:
        raise HTTPException(429, "Too many codes sent to this address. Please try again in an hour.")
    # End the read transaction BEFORE talking to the mail server. Holding one open across
    # a network call is how the outbox lost its work to idle-in-transaction timeouts
    # (P1-35). This also commits anything the caller had pending, which it intends.
    await db.commit()

    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(10**6):06d}"
    dev_code = await _deliver(email, code, purpose)  # raises: nothing has been stored

    now = now_local()
    th = _token_hash(token)
    db.add(
        EmailCode(
            email=email,
            portal=portal,
            purpose=purpose,
            token_hash=th,
            code_hash=_code_hash(th, code),
            user_id=user_id,
            payload=payload,
            attempts=0,
            sends=1,
            created_at=now,
            last_sent_at=now,
            expires_at=now + CODE_TTL,
        )
    )
    await db.commit()
    return _out(token, email, dev_code)


async def _by_token(db: AsyncSession, token: str, portal: str) -> EmailCode:
    row = await db.scalar(select(EmailCode).where(EmailCode.token_hash == _token_hash(token)))
    if not row or row.portal != portal or row.consumed_at is not None:
        # One message for unknown, finished and wrong-portal: distinguishing them would
        # only help someone probing tokens.
        raise HTTPException(400, "This verification has finished or expired. Please start again.")
    return row


async def resend(db: AsyncSession, token: str, portal: str) -> dict:
    row = await _by_token(db, token, portal)
    now = now_local()
    if now - row.created_at > PENDING_LIFETIME:
        raise HTTPException(400, "This verification has finished or expired. Please start again.")
    wait = row.last_sent_at + RESEND_AFTER - now
    if wait.total_seconds() > 0:
        raise HTTPException(
            429, f"Please wait {int(wait.total_seconds()) + 1} seconds before asking for a new code."
        )
    if await _sends_last_hour(db, row.email) >= MAX_SENDS_PER_HOUR:
        raise HTTPException(429, "Too many codes sent to this address. Please try again in an hour.")
    await db.commit()  # no transaction across the mail server, as in start()

    code = f"{secrets.randbelow(10**6):06d}"
    dev_code = await _deliver(row.email, code, row.purpose)

    now = now_local()
    row.code_hash = _code_hash(row.token_hash, code)  # the previous code stops working
    row.attempts = 0
    row.sends += 1
    row.last_sent_at = now
    row.expires_at = now + CODE_TTL
    await db.commit()
    return _out(token, row.email, dev_code)


async def verify(db: AsyncSession, token: str, code: str, portal: str) -> EmailCode:
    """Check a code. On success the row is marked used (the caller commits it together
    with whatever it does next). On failure, raises with a message a person can act on."""
    row = await _by_token(db, token, portal)
    if row.attempts >= MAX_ATTEMPTS:
        raise HTTPException(429, "Too many wrong codes. Ask for a new one.")
    if now_local() > row.expires_at:
        raise HTTPException(410, "This code has expired. Ask for a new one.")
    given = (code or "").strip().replace(" ", "")
    if not (given.isdigit() and len(given) == 6) or not hmac.compare_digest(
        row.code_hash, _code_hash(row.token_hash, given)
    ):
        row.attempts += 1
        await db.commit()
        left = MAX_ATTEMPTS - row.attempts
        raise HTTPException(
            401,
            f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left."
            if left
            else "That code isn't right. Ask for a new one.",
        )
    row.consumed_at = now_local()
    return row


async def purge_old(db: AsyncSession) -> int:
    """Drop codes more than a day old. A pending sign-up's payload holds a password hash,
    so it should not outlive its purpose. Run daily by the worker."""
    result = await db.execute(delete(EmailCode).where(EmailCode.created_at < now_local() - timedelta(days=1)))
    return int(getattr(result, "rowcount", 0) or 0)
