"""Auth dependencies.

Three portals, three separate logins. Each portal has its own cookie, so a
person can be signed in as a patient and as a doctor in the same browser, and
a patient token can never open a doctor or admin endpoint.
"""

from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.db import get_db
from app.models import Doctor, Role, User
from app.security import create_access_token, decode_token
from app.services import sessions

settings = get_settings()

Portal = Literal["patient", "doctor", "admin", "desk"]

PORTAL_ROLES: dict[str, set[Role]] = {
    "patient": {Role.patient},
    "doctor": {Role.doctor},
    "admin": {Role.clinic_admin, Role.super_admin},
    # Product review 4.1: receptionists sign in to their own portal, so a desk session
    # can never reach a doctor endpoint (prescriptions, history, schedule).
    "desk": {Role.receptionist},
}


def cookie_name(portal: str) -> str:
    return f"dc_{portal}"


DB = Annotated[AsyncSession, Depends(get_db)]


SIGN_IN = "Please sign in"


def _user_for(portal: Portal):
    async def dependency(request: Request, response: Response, db: DB) -> User:
        token = request.cookies.get(cookie_name(portal))
        auth = request.headers.get("authorization", "")
        if not token and auth.lower().startswith("bearer "):
            token = auth[7:]
        claims = decode_token(token) if token else None
        if not claims or claims.get("portal") != portal:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, SIGN_IN)
        # A token with no session id predates task P0-14 and is no longer honoured.
        session_id = claims.get("sid")
        if not session_id:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, SIGN_IN)

        session = await sessions.get_live(db, session_id, portal)
        if session is None:
            # Revoked, expired, or for another portal. This is the check that makes
            # logout, "sign out everywhere" and a password change bite immediately.
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, SIGN_IN)

        user = await db.get(User, int(claims["sub"]))
        if (
            not user
            or not user.is_active
            or user.role not in PORTAL_ROLES[portal]
            or session.user_id != user.id
        ):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, SIGN_IN)

        # Keep the session alive while it is in use, and hand back a fresh cookie so
        # the short access token renews without the user ever seeing a 401. Throttled
        # inside touch(), so this is not a write on every request.
        if await sessions.touch(db, session):
            await db.commit()
            response.set_cookie(
                cookie_name(portal),
                create_access_token(user.id, user.role.value, portal, session.id),
                max_age=settings.access_token_minutes * 60,
                httponly=True,
                samesite="lax",
                secure=settings.cookie_secure,
                path="/",
            )
        return user

    return dependency


current_patient = _user_for("patient")
_admin_session = _user_for("admin")
_current_doctor_user = _user_for("doctor")

# The 403 body when an administrator who must use a second factor has not set one up.
# A dict rather than a string so the frontend can branch on `code` (lib/api.ts reads it)
# while people still see a sentence, never an identifier.
MFA_ENROLMENT_REQUIRED = {
    "code": "mfa_enrolment_required",
    "message": "Set up your authenticator app to continue.",
}


def require_second_factor(user: User) -> None:
    """Refuse an administrator who must use MFA and has not enrolled (SEC-01, P0-36).

    Sign-in deliberately lets an unenrolled administrator in, because refusing would
    lock out the first admin of a deployment that predates MFA. This is the other half
    of that bargain, and it was missing: until enrolment is finished, the session opens
    nothing except the screens needed to finish it (see AdminUserEnrolling). Before this
    existed, `ADMIN_MFA_REQUIRED=true` meant only that the login response said so -- a
    password alone still read every patient record.
    """
    from app.services import mfa

    if mfa.required_for(user) and not mfa.is_enrolled(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, MFA_ENROLMENT_REQUIRED)


async def current_admin_user(user: Annotated[User, Depends(_admin_session)]) -> User:
    require_second_factor(user)
    return user


async def optional_user(
    portal: Portal, request: Request, response: Response, db: AsyncSession
) -> User | None:
    """The signed-in user for `portal`, or None -- for routes that accept several kinds
    of caller and decide per request, such as private file downloads. Never raises
    for a missing or invalid session; the caller decides what that means."""
    try:
        return await _user_for(portal)(request, response, db)
    except HTTPException:
        return None


async def current_doctor(db: DB, user: Annotated[User, Depends(_current_doctor_user)]) -> Doctor:
    doctor = await db.scalar(
        select(Doctor)
        .where(Doctor.user_id == user.id)
        .options(selectinload(Doctor.user), selectinload(Doctor.specialty))
    )
    if not doctor:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No doctor profile for this account")
    return doctor


PatientUser = Annotated[User, Depends(current_patient)]
# Every admin endpoint: a session, the admin role, AND a second factor where required.
AdminUser = Annotated[User, Depends(current_admin_user)]
# Only the handful of endpoints an administrator needs in order to FINISH setting up a
# second factor: who am I, what is my MFA status, start, confirm. Nothing that reads
# data, and nothing that changes anyone else's account -- in particular not
# /mfa/reset, or a password alone could wipe another admin's second factor.
AdminUserEnrolling = Annotated[User, Depends(_admin_session)]
CurrentDoctor = Annotated[Doctor, Depends(current_doctor)]
