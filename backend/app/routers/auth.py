from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import DB, PORTAL_ROLES, Portal, _user_for, cookie_name
from app.models import Doctor, PatientProfile, Role, Specialty, User, VerificationStatus
from app.schemas import DoctorApplyIn, LoginIn, OtpRequestIn, OtpVerifyIn, RegisterIn
from app.security import create_access_token, hash_password, verify_password
from app.serializers import user_out
import secrets

from app.services import consent, otp
from app.services.outbox import emit
from app.services.booking import unique_doctor_slug

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()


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
async def login(portal: Portal, body: LoginIn, response: Response, db: DB):
    user = await db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")
    if user.role not in PORTAL_ROLES[portal]:
        # Same message as a wrong password would leak which portal an email belongs to,
        # but a clear hint is kinder here and the email is already proven by the password.
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This account can't sign in to the {portal} portal")
    _set_cookie(response, portal, create_access_token(user.id, user.role.value, portal))
    return {"user": user_out(user)}


@router.post("/{portal}/logout")
async def logout(portal: Portal, response: Response):
    response.delete_cookie(cookie_name(portal), path="/")
    return {"ok": True}


@router.get("/{portal}/me")
async def me(portal: Portal, request: Request, db: DB):
    user = await _user_for(portal)(request, db)
    out = user_out(user)
    if portal == "doctor":
        d = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        out["doctor_id"] = d.id if d else None
        out["verification_status"] = d.verification_status.value if d else None
    return {"user": out}


@router.post("/patient/register", status_code=201)
async def register_patient(body: RegisterIn, response: Response, db: DB):
    if await _email_taken(db, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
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
    await emit(db, "patient.created", user.id, {"user_id": user.id, "name": user.full_name, "phone": user.phone}, user.id)
    await db.commit()
    _set_cookie(response, "patient", create_access_token(user.id, user.role.value, "patient"))
    return {"user": user_out(user)}


@router.post("/doctor/register", status_code=201)
async def register_doctor(body: DoctorApplyIn, response: Response, db: DB):
    """Doctors apply; they stay hidden from patients until an admin verifies them."""
    if await _email_taken(db, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    if not await db.get(Specialty, body.specialty_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown specialty")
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
    _set_cookie(response, "doctor", create_access_token(user.id, user.role.value, "doctor"))
    return {"user": user_out(user)}


# ---------------------------------------------------------------- patient mobile OTP


@router.post("/patient/otp/request")
async def patient_otp_request(body: OtpRequestIn, db: DB):
    return await otp.send_code(db, otp.normalise_phone(body.phone), "patient_login")


@router.post("/patient/otp/verify")
async def patient_otp_verify(body: OtpVerifyIn, response: Response, db: DB):
    """Signs in, or creates the account on first use. A new number is asked for a name first."""
    phone = otp.normalise_phone(body.phone)
    user = await otp.user_by_phone(db, phone)
    if user and user.role != Role.patient:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This number belongs to a doctor or clinic account. Use another number for your patient account.")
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
        await emit(db, "patient.created", user.id, {"user_id": user.id, "name": name, "phone": phone}, user.id)
    await db.commit()
    _set_cookie(response, "patient", create_access_token(user.id, user.role.value, "patient"))
    return {"user": user_out(user)}
