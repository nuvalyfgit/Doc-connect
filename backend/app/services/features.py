"""Feature flags (task P1-27).

The point is to let the big P3 items — payments, WhatsApp, real video, SEO changes —
merge and deploy while still switched off, so they stop being long-lived branches that
drift away from `main`.

Deliberately simple: flags come from configuration, not a database or a third-party
service. Two reasons. A flag read must never be a network call on a request path, and a
flag that can be flipped at runtime by anyone with database access is an unaudited way
to change clinical behaviour. Changing a flag here is a deploy, which means it goes
through review and shows up in the deploy log.

Where a flag gates an integration that needs credentials, the credential is the flag:
`video.provider()` already returns "test" when the 100ms keys are absent, and the EMR
webhook is skipped when no URL is set. Those stay as they are — a second switch for the
same thing is a way to get them out of step.
"""

import logging
from dataclasses import dataclass

from app.config import get_settings

log = logging.getLogger("docconnect.features")


@dataclass(frozen=True)
class Flag:
    name: str
    description: str
    # Whether turning it on is safe without the matching external account/credential.
    needs_setup: str = ""


# Registered so /api/admin/features can list them with context, rather than dumping
# raw setting names at whoever is on call.
REGISTRY: tuple[Flag, ...] = (
    Flag("payments", "Collect the consultation fee at booking (Razorpay).", "Razorpay keys + KYC"),
    Flag("no_show_deposits", "Refundable deposit to reduce no-shows.", "payments"),
    Flag(
        "whatsapp", "Send confirmations, reminders and queue updates on WhatsApp.", "Meta WhatsApp Cloud API"
    ),
    # Mobile sign-in codes. Until a provider is wired in, nothing is sent: production
    # refuses to start with this on (startup_checks), and the /otp/* routes answer 503.
    Flag("sms", "Mobile sign-in codes and reminders by SMS.", "MSG91 + DLT-registered templates"),
    # Sign-up codes are NOT behind this flag: they are always on and need only SMTP_*.
    Flag("email", "Booking confirmations and reminders by email (not built yet).", "SMTP_* settings"),
    Flag("video_consults", "Offer video consultations to patients.", "100ms keys (otherwise test mode)"),
    Flag("waitlist", "Offer a freed slot to the waitlist."),
    # Product review 4.1. Invitations go by email, so this needs SMTP_* in production.
    Flag(
        "reception_desk",
        "Doctors can invite a receptionist to run their front desk (queue, walk-ins, arrivals).",
        "SMTP_* settings (invitations are emailed)",
    ),
    Flag("doctor_self_serve_onboarding", "Doctors can sign themselves up without an invite."),
)

_NAMES = frozenset(f.name for f in REGISTRY)


def enabled(name: str) -> bool:
    """Whether `name` is on. An unregistered name is off, and says so loudly — a typo
    in a flag check would otherwise silently enable a code path nobody reviewed."""
    if name not in _NAMES:
        log.error("unknown feature flag %r checked; treating as off", name)
        return False
    return name in get_settings().enabled_feature_list


def require(name: str) -> None:
    """Refuse the request when a feature is off, with a message a patient can read."""
    from fastapi import HTTPException

    if not enabled(name):
        raise HTTPException(503, "That isn't available yet. Please try the other options.")


def snapshot() -> list[dict]:
    """Every flag with its state, for the admin screen and for a deploy log line."""
    on = get_settings().enabled_feature_list
    return [
        {
            "name": f.name,
            "description": f.description,
            "enabled": f.name in on,
            "needs_setup": f.needs_setup or None,
        }
        for f in REGISTRY
    ]
