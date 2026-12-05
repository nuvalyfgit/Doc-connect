"""Continue with Google, for patients (product review 2.5). See services/google_oauth.py.

Rules:
- Patients only. An address that belongs to a doctor or administrator is sent back to
  its own sign-in: staff accounts keep their password (and authenticator).
- Google has proved the address, so no emailed code is needed; an existing patient
  whose address was unproved is marked proved.
- An account with an authenticator app is sent to the password sign-in, where its
  second factor is asked for. This flow never skips a second factor.
- A new account gets an unusable random password: it signs in with Google.
"""

import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import DB
from app.models import PatientProfile, Role, User
from app.routers.auth import start_session
from app.security import decode_token, hash_password
from app.services import consent, google_oauth, mfa
from app.services.audit import audit
from app.services.clock import now_local
from app.services.outbox import emit

router = APIRouter(prefix="/api/auth/patient/google", tags=["auth"])
settings = get_settings()
STATE_COOKIE = "dc_google_state"
COOKIE_PATH = "/api/auth/patient/google"
HOME = "/appointments"


def safe_next(path: str | None) -> str:
    """Only a path on this site: never //host or a backslash trick (see lib/nav.ts)."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return HOME
    return path


def _require_enabled() -> None:
    if not google_oauth.enabled():
        raise HTTPException(404, "Google sign-in isn't set up")


def _back_to_login(reason: str) -> RedirectResponse:
    resp = RedirectResponse(f"/login?google={reason}", status_code=302)
    resp.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return resp


@router.get("")
async def google_status():
    """Whether to show the button."""
    return {"enabled": google_oauth.enabled()}


@router.get("/start")
async def google_start(next: str = HOME):
    _require_enabled()
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    now = datetime.now(UTC)
    carried = jwt.encode(
        {
            "use": "google_state",
            "state": state,
            "nonce": nonce,
            "next": safe_next(next),
            "exp": now + timedelta(minutes=10),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    resp = RedirectResponse(google_oauth.authorize_url(state, nonce), status_code=302)
    # Lax: sent on the top-level redirect back from Google, never on a cross-site POST.
    resp.set_cookie(
        STATE_COOKIE,
        carried,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path=COOKIE_PATH,
    )
    return resp


@router.get("/callback")
async def google_callback(request: Request, db: DB, code: str = "", state: str = "", error: str = ""):
    _require_enabled()
    if error:
        return _back_to_login("cancelled")
    claims = decode_token(request.cookies.get(STATE_COOKIE) or "")
    if (
        not claims
        or claims.get("use") != "google_state"
        or not state
        or not hmac.compare_digest(state, str(claims.get("state", "")))
    ):
        return _back_to_login("expired")
    try:
        who = await google_oauth.exchange(code, nonce=str(claims.get("nonce", "")))
    except google_oauth.GoogleError as e:
        await audit(db, None, "auth.google_failed", "user", None, {"reason": str(e)[:100]})
        await db.commit()
        return _back_to_login("failed")

    email = who["email"]
    user = await db.scalar(select(User).where(func.lower(User.email) == email))
    if user:
        if not user.is_active:
            return _back_to_login("disabled")
        if user.role != Role.patient:
            return _back_to_login("staff")
        if mfa.is_enrolled(user):
            return _back_to_login("mfa")
        if not user.email_verified_at:
            user.email_verified_at = now_local()
        await audit(db, user.id, "auth.login_google", "user", user.id, {"portal": "patient"})
    else:
        user = User(
            email=email,
            full_name=(who["name"] or email.split("@")[0])[:120],
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role=Role.patient,
            email_verified_at=now_local(),
        )
        db.add(user)
        await db.flush()
        db.add(PatientProfile(user_id=user.id, name=user.full_name, relation="self"))
        for purpose in ("care", "notifications"):
            await consent.grant(db, user.id, purpose)
        await emit(
            db,
            "patient.created",
            user.id,
            {"user_id": user.id, "name": user.full_name, "phone": None},
            user.id,
        )
        await audit(db, user.id, "auth.signup_google", "user", user.id, {"portal": "patient"})

    target = safe_next(str(claims.get("next") or HOME))
    resp = RedirectResponse(target, status_code=302)
    await start_session(db, user, "patient", request, resp)
    resp.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return resp
