import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import DB, PORTAL_ROLES, Portal, _user_for, cookie_name
from app.models import Doctor, PatientProfile, Role, Specialty, User, VerificationStatus
from app.schemas import DoctorApplyIn, LoginIn, MfaVerifyIn, OtpRequestIn, OtpVerifyIn, RegisterIn
from app.security import (
    create_access_token,
    create_mfa_challenge_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.serializers import user_out
from app.services import consent, email_verify, mfa, otp, passwords, ratelimit, sessions
from app.services.audit import audit, client_ip
from app.services.booking import unique_doctor_slug
from app.services.clock import now_local
from app.services.outbox import emit
from app.services.ratelimit import limit

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()


def _client_ip(request: Request) -> str | None:
    """Set by the middleware in main.py; fall back to the socket peer."""
    return client_ip.get() or (request.client.host if request.client else None)


async def start_session(db, user: User, portal: str, request: Request, response: Response) -> str:
    """Create a revocable session and set its cookie (task P0-14).

    Every sign-in path goes through here — password, patient OTP, doctor OTP — so none
    of them can accidentally hand out a token that cannot be revoked.
    """
    s = await sessions.create(
        db,
        user.id,
        portal,
        ip=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    # Committed here, not left to the caller: the cookie we are about to hand out is
    # worthless unless the session row is durable, and a token whose session does not
    # exist is rejected on the very next request.
    await db.commit()
    _set_cookie(response, portal, create_access_token(user.id, user.role.value, portal, s.id))
    return s.id


def _set_cookie(resp: Response, portal: str, token: str) -> None:
    resp.set_cookie(
        cookie_name(portal),
        token,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


async def _email_taken(db, email: str) -> bool:
    return bool(await db.scalar(select(User.id).where(func.lower(User.email) == email.lower())))


@router.post("/{portal}/login")
async def login(portal: Portal, body: LoginIn, request: Request, response: Response, db: DB):
    # Task P0-08: there was no limit here at all, which left every portal — the admin
    # one included — open to credential stuffing.
    key = ratelimit.login_key(portal, body.email, _client_ip(request))
    verdict = await ratelimit.hit(key, settings.login_max_attempts, settings.login_window_seconds)
    if not verdict.allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many sign-in attempts. Try again in a few minutes.",
            headers={"Retry-After": str(verdict.retry_after)},
        )

    user = await db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        # Record the failure for anyone watching the audit log for an attack.
        await audit(
            db,
            user.id if user else None,
            "auth.login_failed",
            "user",
            user.id if user else None,
            {"portal": portal, "email": body.email.lower()},
        )
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")
    if user.role not in PORTAL_ROLES[portal]:
        # Same message as a wrong password would leak which portal an email belongs to,
        # but a clear hint is kinder here and the email is already proven by the password.
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This account can't sign in to the {portal} portal")
    # Correct password: clear the counter so one mistyped attempt followed by the right
    # password doesn't count against the user.
    await ratelimit.reset(key)

    # Second factor (task P0-28). Whoever has set one up uses it, whatever the policy:
    # ADMIN_MFA_REQUIRED decides who MUST enrol, not whose enrolment is honoured. This
    # used to sit inside `if required_for(user)`, so an administrator who had enrolled
    # skipped their second factor entirely whenever the flag was off.
    if mfa.is_enrolled(user):
        await db.commit()
        return {
            "mfa_required": True,
            "mfa_token": create_mfa_challenge_token(user.id, portal),
        }
    if mfa.required_for(user):
        # Not enrolled yet: a session, but deps.require_second_factor confines it to the
        # enrolment screens until setup is finished (SEC-01). Refusing outright would
        # lock out the first administrator of a deployment that predates MFA.
        await audit(db, user.id, "auth.login_without_mfa", "user", user.id, {"portal": portal})
        await db.commit()
        await start_session(db, user, portal, request, response)
        return {"user": user_out(user), "mfa_enrolment_required": True}

    await start_session(db, user, portal, request, response)
    return {"user": user_out(user)}


@router.post("/{portal}/login/mfa")
async def login_mfa(portal: Portal, body: MfaVerifyIn, request: Request, response: Response, db: DB):
    """Second half of an administrator sign-in (task P0-28).

    Rate limited on its own: the challenge token proves the password step passed, so
    without a limit here it would be a 6-digit code to brute force.
    """
    claims = decode_token(body.mfa_token)
    if not claims or claims.get("use") != "mfa" or claims.get("portal") != portal:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That sign-in attempt expired. Start again.")
    user_id = int(claims["sub"])

    key = f"rl:mfa:{user_id}:{_client_ip(request) or 'unknown'}"
    verdict = await ratelimit.hit(key, settings.login_max_attempts, settings.login_window_seconds)
    if not verdict.allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many codes tried. Wait a few minutes.",
            headers={"Retry-After": str(verdict.retry_after)},
        )

    user = await db.get(User, user_id)
    if not user or not user.is_active or user.role not in PORTAL_ROLES[portal]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in")

    if not await mfa.check_second_factor(db, user, body.code):
        await audit(db, user.id, "auth.mfa_failed", "user", user.id, {"portal": portal})
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That code isn't right or has already been used")

    await ratelimit.reset(key)
    left = await mfa.remaining_recovery_codes(db, user.id)
    await audit(db, user.id, "auth.mfa_ok", "user", user.id, {"portal": portal})
    await start_session(db, user, portal, request, response)
    await db.commit()
    return {"user": user_out(user), "recovery_codes_remaining": left}


def _session_id_from(request: Request, portal: str) -> str | None:
    token = request.cookies.get(cookie_name(portal))
    claims = decode_token(token) if token else None
    return claims.get("sid") if claims else None


@router.post("/{portal}/logout")
async def logout(portal: Portal, request: Request, response: Response, db: DB):
    """Ends the session server-side as well as clearing the cookie (task P0-14).

    Deleting the cookie alone left the token valid for its full lifetime, so anyone
    holding a copy stayed signed in after the user thought they had logged out.
    """
    session_id = _session_id_from(request, portal)
    if session_id:
        await sessions.revoke(db, session_id, "logout")
        await db.commit()
    response.delete_cookie(cookie_name(portal), path="/")
    return {"ok": True}


@router.post("/{portal}/logout-all")
async def logout_all(portal: Portal, request: Request, response: Response, db: DB):
    """Sign out of every device and browser (task P0-34).

    What you reach for after losing a phone. Covers every portal this account can use,
    not just the one the request came from.
    """
    session_id = _session_id_from(request, portal)
    claims_token = request.cookies.get(cookie_name(portal))
    claims = decode_token(claims_token) if claims_token else None
    if not claims or claims.get("portal") != portal or not session_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in")
    if await sessions.get_live(db, session_id, portal) is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in")

    user_id = int(claims["sub"])
    ended = await sessions.revoke_all(db, user_id, "logout_all")
    await audit(db, user_id, "auth.logout_all", "user", user_id, {"sessions_ended": ended})
    await db.commit()
    response.delete_cookie(cookie_name(portal), path="/")
    return {"ok": True, "sessions_ended": ended}


@router.get("/{portal}/sessions")
async def my_sessions(portal: Portal, request: Request, db: DB):
    """Where this account is currently signed in (task P0-34)."""
    session_id = _session_id_from(request, portal)
    token = request.cookies.get(cookie_name(portal))
    claims = decode_token(token) if token else None
    if not claims or not session_id or await sessions.get_live(db, session_id, portal) is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in")
    rows = await sessions.list_active(db, int(claims["sub"]))
    return [
        {
            "id": s.id,
            "portal": s.portal,
            "current": s.id == session_id,
            "created_at": s.created_at.isoformat(),
            "last_seen_at": s.last_seen_at.isoformat(),
            "expires_at": s.expires_at.isoformat(),
            # Enough to recognise a device without rendering a full UA string.
            "device": (s.user_agent or "Unknown device")[:80],
            "ip": s.ip,
        }
        for s in rows
    ]


@router.get("/{portal}/me")
async def me(portal: Portal, request: Request, response: Response, db: DB):
    # `_user_for` builds a FastAPI dependency, but the portal is a path parameter here,
    # so the right one can only be chosen per request -- hence the manual call. That
    # means its signature is not checked by anything at import time: when the dependency
    # gained `response` (for the rolling cookie refresh) this call was left at two
    # arguments and every request to it became a 500. `response` is threaded through so
    # /me renews the cookie like every other authenticated route, and
    # test_me_works_on_every_portal covers all three so the next signature change fails
    # a test rather than a deploy.
    user = await _user_for(portal)(request, response, db)
    out = user_out(user)
    if portal == "doctor":
        d = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        out["doctor_id"] = d.id if d else None
        out["verification_status"] = d.verification_status.value if d else None
    return {"user": out}


@router.post("/patient/register", status_code=201, dependencies=[Depends(limit("register", 10, 3600))])
async def register_patient(body: RegisterIn, request: Request, response: Response, db: DB):
    if await _email_taken(db, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    await passwords.validate(body.password)  # task P0-16
    user = User(
        email=body.email.lower(),
        phone=body.phone,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=Role.patient,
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
        {"user_id": user.id, "name": user.full_name, "phone": user.phone},
        user.id,
    )
    await db.commit()
    await start_session(db, user, "patient", request, response)
    # Task P0-15. The account works unverified -- blocking a patient from booking over
    # an unread email would be worse than the risk -- but the address is marked
    # unverified until they follow the link.
    dev_link = await email_verify.send(user)
    out = {"user": user_out(user), "email_verified": False}
    if dev_link:
        out["dev_verification_link"] = dev_link
    return out


@router.post("/doctor/register", status_code=201, dependencies=[Depends(limit("register", 10, 3600))])
async def register_doctor(body: DoctorApplyIn, request: Request, response: Response, db: DB):
    """Doctors apply; they stay hidden from patients until an admin verifies them."""
    if await _email_taken(db, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    if not await db.get(Specialty, body.specialty_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown specialty")
    # Doctors hold other people's records, so they get the stricter rule (task P0-16).
    await passwords.validate(body.password, staff=True)
    user = User(
        email=body.email.lower(),
        phone=body.phone,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=Role.doctor,
    )
    db.add(user)
    await db.flush()
    db.add(
        Doctor(
            user_id=user.id,
            slug=await unique_doctor_slug(db, user.full_name),
            specialty_id=body.specialty_id,
            registration_no=body.registration_no.strip(),
            council=body.council,
            title=body.title,
            experience_years=body.experience_years,
            verification_status=VerificationStatus.pending,
            languages=["English"],
        )
    )
    await db.commit()
    await start_session(db, user, "doctor", request, response)
    return {"user": user_out(user)}


# ---------------------------------------------------------------- patient mobile OTP


@router.post("/patient/otp/request")
async def patient_otp_request(body: OtpRequestIn, db: DB):
    return await otp.send_code(db, otp.normalise_phone(body.phone), "patient_login")


@router.post("/patient/otp/verify")
async def patient_otp_verify(body: OtpVerifyIn, request: Request, response: Response, db: DB):
    """Signs in, or creates the account on first use. A new number is asked for a name first."""
    phone = otp.normalise_phone(body.phone)
    user = await otp.user_by_phone(db, phone)
    if user and user.role != Role.patient:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This number belongs to a doctor or clinic account. Use another number for your patient account.",
        )
    name = (body.full_name or "").strip()
    if not user and len(name) < 2:
        await otp.check_code(db, phone, body.code, consume=False)
        return {"needs_name": True}
    await otp.check_code(db, phone, body.code)
    if user and not user.is_active:
        await db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")
    if not user:
        user = User(
            email=f"{phone[-10:]}@phone.docconnect.invalid",  # placeholder until they add a real email
            phone=phone,
            full_name=name,
            password_hash=hash_password(secrets.token_urlsafe(24)),  # OTP-only account
            role=Role.patient,
        )
        db.add(user)
        await db.flush()
        db.add(PatientProfile(user_id=user.id, name=name, phone=phone, relation="self"))
        for purpose in ("care", "notifications"):
            await consent.grant(db, user.id, purpose)
        await emit(
            db, "patient.created", user.id, {"user_id": user.id, "name": name, "phone": phone}, user.id
        )
    await db.commit()
    await start_session(db, user, "patient", request, response)
    return {"user": user_out(user)}


# ---------------------------------------------------------------- email verification (P0-15)


@router.post("/verify-email/request", dependencies=[Depends(limit("verify_email", 5, 3600))])
async def request_email_verification(body: OtpRequestIn | None = None, *, request: Request, db: DB):
    """Send (or resend) a verification link to the signed-in patient's address.

    Answers the same way whether or not anything was sent, so it cannot be used to
    discover which addresses are registered.
    """
    portal_user = None
    for portal in ("patient", "doctor", "admin"):
        token = request.cookies.get(cookie_name(portal))
        claims = decode_token(token) if token else None
        if claims and claims.get("sid") and await sessions.get_live(db, claims["sid"], portal):
            portal_user = await db.get(User, int(claims["sub"]))
            break
    out: dict = {"ok": True}
    if portal_user and not portal_user.email_verified_at and not portal_user.email.endswith(".invalid"):
        link = await email_verify.send(portal_user)
        if link:
            out["dev_link"] = link  # development only
    return out


@router.post("/verify-email/{token}")
async def confirm_email(token: str, db: DB):
    """Confirm an address from the emailed link.

    Idempotent: following the link twice is a success both times, because people do.
    """
    parsed = email_verify.parse_token(token)
    if not parsed:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That link isn't valid")
    user = await db.get(User, parsed[0])
    if not user or not email_verify.check_token(token, user):
        # One message for every failure: expired, tampered, or for an address that has
        # since changed. Distinguishing them would leak which.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "That link isn't valid any more. Ask for a new one from your account page.",
        )
    if user.email_verified_at:
        return {"ok": True, "already_verified": True}
    user.email_verified_at = now_local()
    await audit(db, user.id, "email.verified", "user", user.id, {"email": user.email})
    await db.commit()
    return {"ok": True, "email": user.email}
