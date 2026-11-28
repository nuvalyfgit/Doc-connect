"""Proof that someone owns the email address they signed up with (task P0-15).

Anyone could register with anyone else's address. That matters here beyond the usual
spam concern: the address is how a patient is identified across the system, it appears
in the doctor's patient export, and it is where a password reset would be sent once
that exists. An unverified address is a foothold for taking over an account later.

Design notes:
  * A signed, stateless token — no table. The signature carries the user id and the
    address, so a token stops working the moment the address changes.
  * Purpose-scoped and separate from the login secret's use, so a verification link
    can never be presented as a session token.
  * No enumeration: asking for a link always answers the same way, whether or not the
    address is registered.
  * Delivery is not wired up yet (task P3-07). Until then the link is logged, and
    returned in the response only in a development environment.
"""

import hashlib
import hmac
import logging
import time

from app.config import get_settings
from app.models import User

log = logging.getLogger("docconnect.email_verify")
settings = get_settings()

TTL_SECONDS = 60 * 60 * 24 * 3  # three days: long enough to find the mail
PURPOSE = "verify-email"


def _signature(user_id: int, email: str, expires: int) -> str:
    """Bound to the address as well as the user, so changing the address invalidates
    any outstanding link."""
    payload = f"{PURPOSE}:{user_id}:{email.strip().lower()}:{expires}"
    return hmac.new(settings.jwt_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:40]


def make_token(user: User) -> str:
    expires = int(time.time()) + TTL_SECONDS
    return f"{user.id}.{expires}.{_signature(user.id, user.email, expires)}"


def parse_token(token: str) -> tuple[int, int] | None:
    """(user_id, expires) when the shape is right. The signature still has to be
    checked against the address, which needs the database — see verify()."""
    try:
        raw_id, raw_exp, _sig = token.split(".", 2)
        return int(raw_id), int(raw_exp)
    except (ValueError, AttributeError):
        return None


def check_token(token: str, user: User) -> bool:
    parsed = parse_token(token)
    if not parsed:
        return False
    user_id, expires = parsed
    if user_id != user.id or expires < time.time():
        return False
    expected = _signature(user.id, user.email, expires)
    # compare_digest: constant time, so a wrong token leaks nothing by how long it takes.
    return hmac.compare_digest(token.rsplit(".", 1)[-1], expected)


def verification_link(user: User, base_url: str = "") -> str:
    path = f"/verify-email/{make_token(user)}"
    return f"{base_url.rstrip('/')}{path}" if base_url else path


async def send(user: User) -> str | None:
    """Queue the verification email. Returns the link only in development.

    No email provider is connected yet (task P3-07), so for now this records that a
    link was issued — without the link itself, which would be a credential in the log.
    """
    link = verification_link(user)
    log.info("email verification link issued for user=%s", user.id)
    return link if not settings.is_protected else None
