"""Password rules, in one place (task P0-16).

Previously the only rule was Pydantic's `min_length=8` on the registration schema, and
app.create_admin had grown its own separate, stricter set. One module so the two can
never drift apart.

Breach checking uses the Have I Been Pwned range API, which is k-anonymous: only the
first five characters of the SHA-1 hash leave this process, so the password itself is
never transmitted and cannot be reconstructed from the request. It fails open — a
network problem must not stop someone signing up — so it is a filter for passwords
already known to attackers, not a guarantee.
"""

import hashlib
import logging
import re

from fastapi import HTTPException

from app.config import get_settings

log = logging.getLogger("docconnect.passwords")

MIN_LENGTH = 10
MIN_LENGTH_STAFF = 12  # doctors and administrators hold other people's records
HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/"

# Defaults shipped in this repo or otherwise well known. Checked before the length
# rule so someone typing the demo password is told what is actually wrong.
KNOWN_DEFAULTS = {
    "demo@1234",
    "password",
    "password1",
    "password123",
    "changeme",
    "change-me",
    "admin",
    "admin123",
    "administrator",
    "docconnect",
    "docconnect123",
    "nuvalyf",
    "nuvalyf123",
    "letmein",
    "welcome",
    "welcome123",
    "qwerty",
    "qwerty123",
    "iloveyou",
    "dev-only-secret-change-me-0123456789abcdef",
}


PASSPHRASE_LENGTH = 16  # from here on, the mix-of-characters rule no longer applies


def policy(*, staff: bool = False) -> dict:
    """The rules as the sign-up form shows them. Served by GET /api/auth/{portal}/
    password-policy, so the hint under the field is read from here and can never again
    say 8 while the rule says 10 (product review 2.3)."""
    return {
        "min_length": MIN_LENGTH_STAFF if staff else MIN_LENGTH,
        "passphrase_length": PASSPHRASE_LENGTH,
        "classes_required": 3,
    }


class WeakPassword(ValueError):
    """Why this password was refused, phrased for the person who typed it."""


def _character_classes(pw: str) -> int:
    return sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))


def check_strength(pw: str, *, staff: bool = False) -> None:
    """Offline rules only. Raises WeakPassword."""
    minimum = MIN_LENGTH_STAFF if staff else MIN_LENGTH

    if pw.strip().lower() in KNOWN_DEFAULTS:
        raise WeakPassword("That is a known default password. Please choose another.")
    if len(pw) < minimum:
        raise WeakPassword(f"Use at least {minimum} characters.")
    if len(pw) > 128:
        raise WeakPassword("Use at most 128 characters.")
    if len(set(pw)) < 5:
        raise WeakPassword("That password repeats too few different characters.")
    # A long passphrase is strong without punctuation, so the class rule only applies
    # below the length where that stops being true.
    if len(pw) < PASSPHRASE_LENGTH and _character_classes(pw) < 3:
        raise WeakPassword(
            "Mix at least three of: lowercase, uppercase, numbers, symbols — "
            "or use a longer passphrase of 16+ characters."
        )
    if re.fullmatch(r"\d+", pw):
        raise WeakPassword("A password of only digits is too easy to guess.")


async def is_breached(pw: str) -> bool:
    """True when this password appears in a known breach corpus.

    Sends only the first 5 hex characters of the SHA-1 hash. Returns False on any
    error: failing open is the right trade for a signup form.
    """
    if not get_settings().password_breach_check:
        return False
    # SHA-1 is mandated by the HIBP range API, not chosen: only the first five
    # characters leave this process, and nothing is stored.
    digest = hashlib.sha1(pw.encode(), usedforsecurity=False).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    try:
        import httpx

        async with httpx.AsyncClient(timeout=3.0) as c:
            r = await c.get(
                HIBP_RANGE_URL + prefix,
                headers={"Add-Padding": "true", "User-Agent": "docconnect-password-check"},
            )
        if r.status_code != 200:
            return False
        for line in r.text.splitlines():
            candidate, _, count = line.partition(":")
            if candidate.strip() == suffix and count.strip() not in ("", "0"):
                return True
        return False
    except Exception as e:
        log.warning("breach check unavailable, allowing password: %s", e)
        return False


async def validate(pw: str, *, staff: bool = False) -> None:
    """Full check. Raises HTTPException(422) so routers can call it directly."""
    try:
        check_strength(pw, staff=staff)
    except WeakPassword as e:
        raise HTTPException(422, str(e)) from None
    if await is_breached(pw):
        raise HTTPException(
            422,
            "That password has appeared in a public data breach, so it is unsafe even if "
            "you have not used it elsewhere. Please choose a different one.",
        )
