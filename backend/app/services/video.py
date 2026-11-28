"""Video rooms. 100ms when keys are set, a built-in test mode otherwise.

100ms: one room per appointment (region India), joined through 100ms's
ready-made call page using a per-role room code. Recording stays off in the
template. The room is disabled once the visit ends, so its link stops working.

Test mode (no keys): the same flow end to end, with a placeholder call screen.
"""

import logging
import time
import uuid

import httpx
import jwt

from app.config import get_settings

log = logging.getLogger("docconnect.video")
settings = get_settings()
API = "https://api.100ms.live/v2"


class VideoError(Exception):
    pass


def provider() -> str:
    s = settings
    return "100ms" if s.hms_access_key and s.hms_secret and s.hms_template_id and s.hms_subdomain else "test"


def _management_token() -> str:
    now = int(time.time())
    payload = {
        "access_key": settings.hms_access_key,
        "type": "management",
        "version": 2,
        "iat": now,
        "nbf": now,
        "exp": now + 600,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.hms_secret, algorithm="HS256")


async def _call(method: str, path: str, json: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.request(
                method, API + path, json=json, headers={"Authorization": f"Bearer {_management_token()}"}
            )
    except httpx.HTTPError as e:
        raise VideoError("Couldn't reach the video service. Try again in a moment.") from e
    if r.status_code >= 400:
        log.warning("100ms %s %s -> %s %s", method, path, r.status_code, r.text[:300])
        raise VideoError("The video service had a problem. Try again in a moment.")
    return r.json() if r.content else {}


async def ensure_room(code: str, existing: str | None) -> str:
    """Create the appointment's room once; later calls reuse it."""
    if existing:
        return existing
    if provider() == "test":
        return f"test-{code}"
    room = await _call(
        "POST",
        "/rooms",
        {
            "name": f"dc-{code.lower()}",
            "template_id": settings.hms_template_id,
            "region": "in",
            "description": "DocConnect consult",
        },
    )
    return room["id"]


async def join_url(room_id: str, role: str) -> str | None:
    """Link to the ready-made call page for this role. None in test mode."""
    if provider() == "test":
        return None
    hms_role = settings.hms_role_doctor if role == "doctor" else settings.hms_role_patient
    codes = (await _call("GET", f"/room-codes/room/{room_id}")).get("data") or []
    if not any(c.get("role") == hms_role and c.get("enabled") for c in codes):
        codes = (await _call("POST", f"/room-codes/room/{room_id}")).get("data") or []
    code = next((c["code"] for c in codes if c.get("role") == hms_role and c.get("enabled")), None)
    if not code:
        raise VideoError("The video room isn't set up for this role. Check the 100ms template roles.")
    return f"https://{settings.hms_subdomain}.app.100ms.live/meeting/{code}"


async def close_room(room_id: str | None) -> None:
    """Best effort: disable the room after the visit so the link stops working."""
    if not room_id or provider() == "test" or room_id.startswith("test-"):
        return
    try:
        await _call("POST", f"/rooms/{room_id}", {"enabled": False})
    except VideoError:
        log.warning("couldn't disable 100ms room %s", room_id)
