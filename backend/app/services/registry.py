"""Medical registry checks: ABDM HPR / NMC IMR for doctors, HFR for facilities.

Not connected yet. Every doctor and workplace goes to manual review by a
platform admin. When the ABDM sandbox credentials arrive, implement the
lookups here and switch REGISTRY_MODE to "abdm"; callers don't change.
"""

from app.config import get_settings


def mode() -> str:
    return get_settings().registry_mode


async def check_doctor(registration_no: str, council: str, year: int | None, hpr_id: str | None) -> dict:
    """Returns how the identity was checked and what the admin should look at."""
    return {
        "method": "manual",
        "result": "needs_review",
        "note": "Registry not connected yet. Check the registration on the council or NMC website.",
    }


async def check_facility(kind: str, hfr_id: str | None) -> dict:
    return {
        "method": "manual",
        "result": "needs_review",
        "note": "Facility registry not connected yet. Check the clinic details and proof.",
    }
