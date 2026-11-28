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

Portal = Literal["patient", "doctor", "admin"]

PORTAL_ROLES: dict[str, set[Role]] = {
    "patient": {Role.patient},
    "doctor": {Role.doctor},
    "admin": {Role.clinic_admin, Role.super_admin},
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
current_admin_user = _user_for("admin")
_current_doctor_user = _user_for("doctor")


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
AdminUser = Annotated[User, Depends(current_admin_user)]
CurrentDoctor = Annotated[Doctor, Depends(current_doctor)]
