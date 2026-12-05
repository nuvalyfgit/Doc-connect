"""Doctor sign-up and verification (three gates, see services/verification.py).

Mobile OTP sign-in, the profile form (gate I), facilities (gate II), the
reception confirmation link (gate III), schedule and fee, submit and appeal.
"""

import difflib
import re
import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.deps import DB, _current_doctor_user, optional_user, require_second_factor
from app.models import (
    Appointment,
    AuditLog,
    Clinic,
    ConsultMode,
    Doctor,
    DoctorDocument,
    OgdHospital,
    Practice,
    Role,
    ScheduleRule,
    Specialty,
    User,
    VerificationStatus,
    Workplace,
    WorkplaceKind,
    WorkplaceStatus,
)
from app.routers.auth import start_session
from app.schemas import OtpRequestIn, OtpVerifyIn
from app.security import hash_password
from app.serializers import iso, user_out
from app.services import consent, features, otp, registry, storage
from app.services import verification as v
from app.services.audit import audit
from app.services.booking import unique_doctor_slug
from app.services.clock import now_local
from app.services.notify import inbox, mark_all_read, notify

router = APIRouter(prefix="/api", tags=["doctor-onboarding"])
settings = get_settings()
DoctorUser = Annotated[User, Depends(_current_doctor_user)]
MAX_WORKPLACES = 5


class IdentityIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    system_of_medicine: Literal["allopathy", "dentistry", "homoeopathy"]
    specialty_id: int | None = None  # department, allopathy only
    title: str = Field(min_length=2, max_length=160)  # qualifications, base degree first
    registration_no: str = Field(min_length=3, max_length=60)
    council: str = Field(min_length=2, max_length=120)
    registration_year: int | None = Field(default=None, ge=1950, le=2100)
    experience_years: int = Field(default=0, ge=0, le=70)
    gender: Literal["female", "male", "other"] | None = None
    languages: list[str] = Field(default_factory=list, max_length=10)
    bio: str = Field(default="", max_length=1000)


class FacilityIn(BaseModel):
    kind: Literal["private_hospital", "public_hospital", "clinic"]
    name: str = Field(min_length=3, max_length=160)
    address: str = Field(min_length=5, max_length=255)
    locality: str = Field(default="", max_length=80)
    state: str
    district: str = Field(min_length=2, max_length=80)
    pincode: str = Field(pattern=r"^\d{6}$")
    reception_phone: str | None = Field(default=None, max_length=20)
    reception_email: str | None = Field(default=None, max_length=255)
    rohini_id: str | None = Field(default=None, max_length=30)
    ogd_hospital_id: int | None = None


class FacilityEditIn(BaseModel):
    """A facility's details after it was added (product review 3.3). The kind and the
    national-list link are fixed: to change those, remove the facility and add it again."""

    name: str = Field(min_length=3, max_length=160)
    address: str = Field(min_length=5, max_length=255)
    locality: str = Field(default="", max_length=80)
    state: str
    district: str = Field(min_length=2, max_length=80)
    pincode: str = Field(pattern=r"^\d{6}$")
    reception_phone: str | None = Field(default=None, max_length=20)
    reception_email: str | None = Field(default=None, max_length=255)
    rohini_id: str | None = Field(default=None, max_length=30)
    # The map pin (review 2.1). Only changed when sent; within India's bounds.
    latitude: float | None = Field(default=None, ge=6, le=37.5)
    longitude: float | None = Field(default=None, ge=68, le=97.5)


# A changed facility is confirmed again by its reception. Capped so the edit form
# can't be used to send link after link to someone.
RECHECKS_PER_DAY = 3


# ---------------------------------------------------------------- mobile OTP


@router.post("/auth/doctor/otp/request")
async def otp_request(body: OtpRequestIn, db: DB):
    # Off until an SMS provider exists: no text was ever sent, and this join creates a
    # doctor with no email at all, which would get round the rule that every doctor's
    # address is proved first. Doctors join with email at /api/auth/doctor/join.
    features.require("sms")
    return await otp.send_code(db, otp.normalise_phone(body.phone), "doctor_login")


@router.post("/auth/doctor/otp/verify")
async def otp_verify(body: OtpVerifyIn, request: Request, response: Response, db: DB):
    features.require("sms")  # see otp_request
    phone = otp.normalise_phone(body.phone)
    await otp.check_code(db, phone, body.code)
    user = await otp.user_by_phone(db, phone)
    if user and user.role != Role.doctor:
        await db.commit()
        raise HTTPException(
            403, "This number belongs to a patient or clinic account. Doctors need their own number."
        )
    if user and not user.is_active:
        await db.commit()
        raise HTTPException(403, "This account is disabled")
    if not user:
        # Gated here rather than at the OTP step, so an existing doctor can always sign
        # in: turning self-serve off means "no new accounts from this number", not
        # "nobody gets in". With it off, an administrator creates the doctor first and
        # this same number then logs in normally.
        if not features.enabled("doctor_self_serve_onboarding"):
            await db.commit()
            raise HTTPException(
                403,
                "We're onboarding doctors by invitation at the moment. "
                "Ask the clinic you work with to add you, or write to us.",
            )
        user = User(
            email=f"{phone[-10:]}@phone.docconnect.invalid",
            phone=phone,
            full_name="New doctor",
            password_hash=hash_password(secrets.token_urlsafe(24)),
            role=Role.doctor,
        )
        db.add(user)
    await db.commit()
    await start_session(db, user, "doctor", request, response)
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
    live = doctor and doctor.verification_status == VerificationStatus.verified
    return {"user": user_out(user), "next": "/doctor" if live else "/doctor/onboarding"}


# ---------------------------------------------------------------- reference data


@router.get("/verification/options")
async def options():
    return {
        "systems": [
            {
                "value": k,
                "label": s["label"],
                "register": s["register"],
                "degree": s["degree"],
                "councils": v.councils(k),
            }
            for k, s in v.SYSTEMS.items()
        ],
        "states": v.STATES,
    }


@router.get("/facilities/ogd")
async def ogd_search(db: DB, q: str = "", state: str = "", district: str = "", pincode: str = ""):
    """Government hospitals from the OGD directory, fuzzy-matched by name."""
    stmt = select(OgdHospital)
    if state:
        stmt = stmt.where(OgdHospital.state == state)
    if district:
        stmt = stmt.where(func.lower(OgdHospital.district) == district.strip().lower())
    if pincode:
        stmt = stmt.where(OgdHospital.pincode == pincode)
    rows = list(await db.scalars(stmt.limit(2000)))
    ql = q.strip().lower()

    def score(r):
        return 1.0 if ql in r.name.lower() else difflib.SequenceMatcher(None, ql, r.name.lower()).ratio()

    ranked = sorted(rows, key=score, reverse=True) if ql else rows
    return [
        {
            "id": r.id,
            "name": r.name,
            "address": r.address,
            "district": r.district,
            "state": r.state,
            "pincode": r.pincode,
        }
        for r in ranked[:8]
        if not ql or score(r) >= 0.45
    ]


# ---------------------------------------------------------------- state


async def _doctor(db, user: User) -> Doctor | None:
    return await db.scalar(
        select(Doctor)
        .where(Doctor.user_id == user.id)
        .options(selectinload(Doctor.specialty), selectinload(Doctor.user))
        .execution_options(populate_existing=True)
    )


async def _workplaces(db, doctor_id: int) -> list[Workplace]:
    return list(
        await db.scalars(
            select(Workplace)
            .where(Workplace.doctor_id == doctor_id)
            .options(
                selectinload(Workplace.clinic), selectinload(Workplace.practice).selectinload(Practice.rules)
            )
            .order_by(Workplace.id)
            .execution_options(populate_existing=True)
        )
    )


async def _docs(db, doctor_id: int) -> list[DoctorDocument]:
    return list(
        await db.scalars(
            select(DoctorDocument).where(DoctorDocument.doctor_id == doctor_id).order_by(DoctorDocument.id)
        )
    )


def workplace_out(w: Workplace, docs: list[DoctorDocument]) -> dict:
    p = w.practice
    return {
        "id": w.id,
        "kind": w.kind.value,
        "status": w.status.value,
        "note": w.note,
        "state": w.state,
        "district": w.district,
        "pincode": w.pincode,
        "rohini_id": w.rohini_id,
        "ogd_hospital_id": w.ogd_hospital_id,
        "reception_phone": w.reception_phone,
        "reception_email": w.reception_email,
        "confirm_status": w.confirm_status,
        "link_channel": v.link_channel(w),
        "confirm_expires_at": iso(w.confirm_expires_at),
        "confirmed_via": w.confirmed_via,
        "sends_left": max(0, v.MAX_SENDS - w.confirm_sends),
        "dev_link": w.dev_link,
        "bookable": v.facility_ok(w),
        "documents": [v.doc_out(d) for d in docs if d.workplace_id == w.id],
        "clinic": {
            "id": w.clinic.id,
            "name": w.clinic.name,
            "address": w.clinic.address,
            "locality": w.clinic.locality,
            "city": w.clinic.city,
            "phone": w.clinic.phone,
            "latitude": w.clinic.latitude,
            "longitude": w.clinic.longitude,
        },
        "practice": {
            "id": p.id,
            "fee": p.fee,
            "slot_minutes": p.slot_minutes,
            "is_active": p.is_active,
            "rules": [
                {
                    "weekday": r.weekday,
                    "start_time": r.start_time.strftime("%H:%M"),
                    "end_time": r.end_time.strftime("%H:%M"),
                }
                for r in sorted(p.rules, key=lambda r: (r.weekday, r.start_time))
            ],
        },
    }


def _missing(d: Doctor | None, wps: list[Workplace], docs: list[DoctorDocument]) -> list[str]:
    if not d:
        return ["Fill in your profile and registration details", "Add at least one hospital or clinic"]
    kinds = {x.kind for x in docs if x.workplace_id is None}
    out = []
    if "gov_id" not in kinds:
        out.append("Upload a government ID")
    if "photo" not in kinds:
        out.append("Upload a professional photo")
    if d.profile_status == "needs_info":
        if d.digilocker_unavailable:
            if not {"state_cert", "degree_cert"} <= kinds:
                out.append(
                    f"Upload your State Registration Certificate and {v.SYSTEMS[d.system_of_medicine]['degree']} degree certificate"
                )
        elif "digilocker_cert" not in kinds:
            out.append("Upload your DigiLocker-verified State Council Registration Certificate")
    if not wps:
        out.append("Add at least one hospital or clinic")
    for w in wps:
        n = w.clinic.name
        wk = {x.kind for x in docs if x.workplace_id == w.id}
        if w.kind == WorkplaceKind.clinic and "facility_cert" not in wk:
            out.append(f"Upload the establishment certificate or trade/health licence for {n}")
        if w.kind == WorkplaceKind.private_hospital and not w.rohini_id and "facility_cert" not in wk:
            out.append(f"Add the ROHINI ID or upload the registration certificate for {n}")
        if w.kind == WorkplaceKind.public_hospital and not w.ogd_hospital_id and "letterhead" not in wk:
            out.append(f"Upload the hospital letterhead for {n}")
        if not w.practice.fee:
            out.append(f"Set your consultation fee at {n}")
        if not w.practice.rules:
            out.append(f"Add at least one weekly session at {n}")
    return out


@router.get("/doctor/onboarding")
async def onboarding_state(user: DoctorUser, db: DB):
    d = await _doctor(db, user)
    wps = await _workplaces(db, d.id) if d else []
    docs = await _docs(db, d.id) if d else []
    profile = (d.profile_status or "draft") if d else "draft"
    return {
        "status": d.verification_status.value if d else "onboarding",
        "profile": {
            "status": profile,
            "note": d.profile_note if d else None,
            "system": d.system_of_medicine if d else None,
            "digilocker_unavailable": bool(d and d.digilocker_unavailable),
            "digilocker_prompt": v.DIGILOCKER_PROMPT if profile == "needs_info" else None,
            "appealed": bool(d and d.appealed_at),
            "appeal_note": d.appeal_note if d else None,
        },
        "editable": profile in ("draft", "needs_info", "rejected", "verified"),
        "registry_mode": registry.mode(),
        "phone": user.phone,
        "identity": None
        if not d
        else {
            "full_name": user.full_name,
            "email": None if user.email.endswith(".invalid") else user.email,
            "system_of_medicine": d.system_of_medicine,
            "specialty_id": d.specialty_id,
            "specialty": d.specialty.name,
            "title": d.title,
            "registration_no": d.registration_no,
            "council": d.council,
            "registration_year": d.registration_year,
            "experience_years": d.experience_years,
            "gender": d.gender,
            "languages": d.languages or [],
            "bio": d.bio,
        },
        # Government IDs are visible to admins only, so the doctor gets no link to it.
        "documents": [v.doc_out(x, with_url=x.kind != "gov_id") for x in docs if x.workplace_id is None],
        "workplaces": [workplace_out(w, docs) for w in wps],
        "missing": _missing(d, wps, docs),
    }


# ---------------------------------------------------------------- gate I: profile


async def _specialty_for(db, system: str, specialty_id: int | None) -> int:
    if system == "allopathy":
        if not specialty_id or not await db.get(Specialty, specialty_id):
            raise HTTPException(422, "Pick your department")
        return specialty_id
    slug, name = ("dentist", "Dentist") if system == "dentistry" else ("homoeopath", "Homoeopath")
    s = await db.scalar(select(Specialty).where(Specialty.slug == slug))
    if not s:
        s = Specialty(name=name, slug=slug, blurb="Homoeopathic care", keywords="homeopathy,homoeopathy")
        db.add(s)
        await db.flush()
    return s.id


@router.put("/doctor/onboarding/identity")
async def save_identity(body: IdentityIn, user: DoctorUser, db: DB):
    d = await _doctor(db, user)
    if d and d.profile_status in ("in_review", "suspended"):
        raise HTTPException(
            409,
            "Your profile is locked while it's being reviewed"
            if d.profile_status == "in_review"
            else "Your account is suspended",
        )
    if body.council not in v.councils(body.system_of_medicine):
        raise HTTPException(422, "Pick your council from the list")
    spec = await _specialty_for(db, body.system_of_medicine, body.specialty_id)
    reg = body.registration_no.strip().upper()
    others = select(Doctor.id).where(Doctor.user_id != user.id)
    if await db.scalar(
        others.where(
            func.upper(Doctor.registration_no) == reg, func.lower(Doctor.council) == body.council.lower()
        )
    ):
        raise HTTPException(
            409, "This registration number is already linked to another account. Our team will look into it."
        )
    if body.email:
        email = body.email.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise HTTPException(422, "Enter a valid email address")
        if await db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != user.id)):
            raise HTTPException(409, "This email is already used by another account")
        if email != (user.email or "").lower():
            # A new address is an unproved address. Keeping the old proof would let a
            # verified account swap in any email unchecked; this way the next sign-in
            # emails a code to the new one first.
            user.email_verified_at = None
        user.email = email
    user.full_name = "Dr. " + re.sub(r"^(dr\.?\s+)", "", body.full_name.strip(), flags=re.I)

    if not d:
        d = Doctor(
            user_id=user.id,
            slug=await unique_doctor_slug(db, user.full_name),
            specialty_id=spec,
            registration_no=reg,
            council=body.council,
            verification_status=VerificationStatus.onboarding,
            profile_status="draft",
        )
        db.add(d)
        await db.flush()
    # Re-check trigger: a verified doctor who changes council or registration ID goes back to review.
    if d.profile_status == "verified" and (reg != d.registration_no or body.council != d.council):
        await audit(
            db,
            user.id,
            "doctor.registration_changed",
            "doctor",
            d.id,
            {"from": f"{d.council} {d.registration_no}", "to": f"{body.council} {reg}"},
        )
        d.profile_status = "in_review"
        d.registry_result = None
        d.profile_note = "You changed your registration details, so we're checking them again."
    d.system_of_medicine = body.system_of_medicine
    d.specialty_id = spec
    d.registration_no = reg
    d.council = body.council
    d.registration_year = body.registration_year
    d.title = body.title.strip()
    d.experience_years = body.experience_years
    d.gender = body.gender
    d.languages = [x.strip() for x in body.languages if x.strip()] or ["English"]
    d.bio = body.bio.strip()
    d.identity_method = "manual"
    await v.refresh_badge(db, d)
    await audit(
        db,
        user.id,
        "doctor.profile",
        "doctor",
        d.id,
        {"system": body.system_of_medicine, "registration_no": reg, "council": body.council},
    )
    await db.commit()
    return await onboarding_state(user, db)


@router.post("/doctor/onboarding/documents", status_code=201)
async def upload_document(
    user: DoctorUser,
    db: DB,
    kind: str = Form(...),
    workplace_id: int | None = Form(None),
    file: UploadFile = File(...),
):
    d = await _doctor(db, user)
    if not d:
        raise HTTPException(409, "Fill in your profile first")
    if workplace_id is not None and not await db.scalar(
        select(Workplace.id).where(Workplace.id == workplace_id, Workplace.doctor_id == d.id)
    ):
        raise HTTPException(404, "Facility not found")
    doc = await v.save_upload(db, d.id, kind, file, workplace_id)
    await audit(
        db,
        user.id,
        "document.upload",
        "doctor",
        d.id,
        {"kind": kind, "workplace_id": workplace_id, "file": doc.filename},
    )
    await db.commit()
    return await onboarding_state(user, db)


@router.put("/doctor/onboarding/digilocker")
async def digilocker_unavailable(body: dict, user: DoctorUser, db: DB):
    """'My State Council is not available on DigiLocker': upload the certificate scan and degree instead."""
    d = await _doctor(db, user)
    if not d:
        raise HTTPException(409, "Fill in your profile first")
    d.digilocker_unavailable = bool(body.get("unavailable"))
    await db.commit()
    return await onboarding_state(user, db)


# ---------------------------------------------------------------- gates II and III: facilities


async def _check_reception_contact(db, user: User, phone: str | None, email: str | None) -> None:
    """Gate III is the facility's reception confirming the doctor works there. A contact
    that reaches the doctor (or any doctor) instead would let them confirm themselves,
    so it is refused (product review 3.10). This used to compare the phone with the
    doctor's own only, and only when the account had one: email-joined doctors usually
    don't, and the reception email was never checked at all."""
    own = "Use the facility's own reception {what}, not yours: they confirm you work there."
    if email and email == (user.email or "").lower():
        raise HTTPException(422, own.format(what="email"))
    if phone and user.phone and re.sub(r"\D", "", user.phone)[-10:] == phone[-10:]:
        raise HTTPException(422, own.format(what="number"))
    doctor_contact = (
        "This {what} belongs to a doctor's account on DocConnect. Use the facility's own reception {what}."
    )
    if phone and await db.scalar(
        select(User.id).where(User.role == Role.doctor, User.phone.like(f"%{phone[-10:]}")).limit(1)
    ):
        raise HTTPException(422, doctor_contact.format(what="number"))
    if email and await db.scalar(
        select(User.id).where(User.role == Role.doctor, func.lower(User.email) == email).limit(1)
    ):
        raise HTTPException(422, doctor_contact.format(what="email"))


@router.post("/doctor/onboarding/workplaces", status_code=201)
async def add_workplace(body: FacilityIn, user: DoctorUser, db: DB):
    d = await _doctor(db, user)
    if not d:
        raise HTTPException(409, "Fill in your profile first")
    if d.profile_status == "suspended":
        raise HTTPException(409, "Your account is suspended")
    wps = await _workplaces(db, d.id)
    if len(wps) >= MAX_WORKPLACES:
        raise HTTPException(422, f"You can add up to {MAX_WORKPLACES} facilities")
    if body.state not in v.STATES:
        raise HTTPException(422, "Pick the state from the list")
    phone = otp.normalise_phone(body.reception_phone) if body.reception_phone else None
    email = (body.reception_email or "").strip().lower() or None
    if not phone and not email:
        raise HTTPException(
            422,
            "Add the reception or admin phone number or email. We send them a link to confirm you work there.",
        )
    await _check_reception_contact(db, user, phone, email)
    ogd = None
    if body.kind == "public_hospital" and body.ogd_hospital_id:
        ogd = await db.get(OgdHospital, body.ogd_hospital_id)
        if not ogd:
            raise HTTPException(422, "Pick the hospital from the list again")
    name = (ogd.name if ogd else body.name.strip())[:160]
    if any(w.clinic.name.lower() == name.lower() and w.pincode == body.pincode for w in wps):
        raise HTTPException(409, "You've already added this facility")

    clinic = Clinic(
        name=name,
        address=body.address.strip(),
        locality=body.locality.strip() or body.district.strip(),
        city=body.district.strip(),
        phone=phone,
        is_active=False,
    )
    db.add(clinic)
    await db.flush()
    practice = Practice(
        doctor_id=d.id,
        clinic_id=clinic.id,
        mode=ConsultMode.in_clinic,
        fee=0,
        slot_minutes=15,
        is_active=False,
    )
    db.add(practice)
    await db.flush()
    # A public hospital picked from the OGD list needs no further facility check (gate II).
    w = Workplace(
        doctor_id=d.id,
        kind=WorkplaceKind(body.kind),
        clinic_id=clinic.id,
        practice_id=practice.id,
        state=body.state,
        district=body.district.strip(),
        pincode=body.pincode,
        rohini_id=(body.rohini_id or "").strip() or None,
        ogd_hospital_id=ogd.id if ogd else None,
        reception_phone=phone,
        reception_email=email,
        status=WorkplaceStatus.verified if ogd else WorkplaceStatus.in_review,
    )
    w.clinic = clinic
    db.add(w)
    await db.flush()
    await v.send_confirmation(db, w, d, user.full_name)  # gate III is never skipped
    await audit(
        db, user.id, "facility.add", "workplace", w.id, {"kind": body.kind, "name": name, "ogd": bool(ogd)}
    )
    await db.commit()
    return await onboarding_state(user, db)


@router.post("/doctor/onboarding/workplaces/{workplace_id}/resend")
async def resend_link(workplace_id: int, user: DoctorUser, db: DB):
    d = await _doctor(db, user)
    w = await db.scalar(
        select(Workplace)
        .where(Workplace.id == workplace_id, Workplace.doctor_id == (d.id if d else -1))
        .options(selectinload(Workplace.clinic))
    )
    if not w:
        raise HTTPException(404, "Facility not found")
    if w.confirm_status == "approved":
        raise HTTPException(409, "The facility has already confirmed you")
    await v.send_confirmation(db, w, d, user.full_name)
    await db.commit()
    return await onboarding_state(user, db)


@router.put("/doctor/onboarding/workplaces/{workplace_id}")
async def edit_workplace(workplace_id: int, body: FacilityEditIn, user: DoctorUser, db: DB):
    """Correct a facility after adding it, including after it is verified (product review 3.3).

    The locality, which only helps patients find the place, changes at once. What the
    checks were about changes the checks: a new name, address, state, district,
    pincode or ROHINI ID sends the facility back to our team (gate II) and to its
    reception (gate III), since what they checked and confirmed was the old facility.
    A new reception contact is asked to confirm (gate III). Until then patients can't
    book this facility; bookings already made are kept. Hours and fee have their own
    endpoint and never need a re-check.
    """
    d = await _doctor(db, user)
    if not d:
        raise HTTPException(404, "Facility not found")
    if d.profile_status == "suspended":
        raise HTTPException(409, "Your account is suspended")
    wps = await _workplaces(db, d.id)
    w = next((x for x in wps if x.id == workplace_id), None)
    if not w:
        raise HTTPException(404, "Facility not found")
    if body.state not in v.STATES:
        raise HTTPException(422, "Pick the state from the list")
    phone = otp.normalise_phone(body.reception_phone) if body.reception_phone else None
    email = (body.reception_email or "").strip().lower() or None
    if not phone and not email:
        raise HTTPException(
            422,
            "Add the reception or admin phone number or email. We send them a link to confirm you work there.",
        )
    clinic = w.clinic
    new = {
        "name": body.name.strip()[:160],
        "address": body.address.strip(),
        "state": body.state,
        "district": body.district.strip(),
        "pincode": body.pincode,
        "rohini_id": (body.rohini_id or "").strip() or None,
    }
    old = {
        "name": clinic.name,
        "address": clinic.address,
        "state": w.state,
        "district": w.district,
        "pincode": w.pincode,
        "rohini_id": w.rohini_id,
    }
    if w.kind != WorkplaceKind.private_hospital:
        new["rohini_id"] = old["rohini_id"]  # only private hospitals have one
    changed = sorted(k for k in new if new[k] != old[k])
    contact_changed = (phone, email) != (w.reception_phone, w.reception_email)
    if w.ogd_hospital_id and changed:
        raise HTTPException(
            422,
            "This hospital was picked from the national hospital list, so its name and address come from "
            "there. If it's the wrong one, remove it and add the right one.",
        )
    pin_sent = bool({"latitude", "longitude"} & body.model_fields_set)
    if pin_sent and (body.latitude is None) != (body.longitude is None):
        raise HTTPException(422, "Give both latitude and longitude, or neither")
    pin_changed = pin_sent and (body.latitude, body.longitude) != (clinic.latitude, clinic.longitude)
    if (changed or pin_changed) and await db.scalar(
        select(Practice.id).where(Practice.clinic_id == clinic.id, Practice.id != w.practice_id).limit(1)
    ):
        raise HTTPException(
            409, "Other doctors are listed at this facility, so its details can only be changed by our team."
        )
    if changed and any(
        x.id != w.id and x.clinic.name.lower() == new["name"].lower() and x.pincode == new["pincode"]
        for x in wps
    ):
        raise HTTPException(409, "You've already added this facility")
    if contact_changed:
        await _check_reception_contact(db, user, phone, email)
    recheck = bool(changed) or contact_changed
    if recheck:
        since = now_local() - timedelta(days=1)
        recent = await db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.action == "facility.recheck",
                AuditLog.entity_id == str(w.id),
                AuditLog.at >= since,
            )
        )
        if (recent or 0) >= RECHECKS_PER_DAY:
            raise HTTPException(
                429, "You've changed this facility's details several times today. Try again tomorrow."
            )

    clinic.locality = body.locality.strip() or new["district"]
    # The map pin only helps patients estimate travel time, so it changes at once.
    if pin_changed:
        clinic.latitude, clinic.longitude = body.latitude, body.longitude
    if changed:
        clinic.name = new["name"]
        clinic.address = new["address"]
        clinic.city = new["district"]
        w.state = new["state"]
        w.district = new["district"]
        w.pincode = new["pincode"]
        w.rohini_id = new["rohini_id"]
        w.status = WorkplaceStatus.in_review
        w.note = "You changed the facility's details, so we're checking them again."
    if contact_changed:
        w.reception_phone = phone
        w.reception_email = email
        clinic.phone = phone
    if recheck:
        # Start gate III again: the old link dies, and the sends count starts over for
        # what is now a different facility or a different contact.
        w.confirm_status = "not_sent"
        w.confirm_token_hash = None
        w.confirmed_at = None
        w.confirmed_via = None
        w.confirm_sends = 0
        await v.send_confirmation(db, w, d, user.full_name)
        await audit(
            db,
            user.id,
            "facility.recheck",
            "workplace",
            w.id,
            {"fields": changed, "contact": contact_changed},
        )
    await v.refresh_badge(db, d)
    await audit(
        db,
        user.id,
        "facility.edit",
        "workplace",
        w.id,
        {"fields": changed, "contact": contact_changed, "map_pin": pin_changed},
    )
    await db.commit()
    return await onboarding_state(user, db)


@router.delete("/doctor/onboarding/workplaces/{workplace_id}")
async def remove_workplace(workplace_id: int, user: DoctorUser, db: DB):
    d = await _doctor(db, user)
    w = await db.scalar(
        select(Workplace).where(Workplace.id == workplace_id, Workplace.doctor_id == (d.id if d else -1))
    )
    if not w:
        raise HTTPException(404, "Facility not found")
    if await db.scalar(select(Appointment.id).where(Appointment.practice_id == w.practice_id)):
        raise HTTPException(409, "This facility has bookings, so it can't be removed")
    practice_id, clinic_id = w.practice_id, w.clinic_id
    await db.execute(delete(DoctorDocument).where(DoctorDocument.workplace_id == w.id))
    await db.delete(w)
    await db.flush()
    await db.execute(delete(ScheduleRule).where(ScheduleRule.practice_id == practice_id))
    await db.execute(delete(Practice).where(Practice.id == practice_id))
    clinic = await db.get(Clinic, clinic_id)
    if (
        clinic
        and not clinic.is_active
        and not await db.scalar(select(Practice.id).where(Practice.clinic_id == clinic_id))
    ):
        await db.delete(clinic)
    await v.refresh_badge(db, d)
    await db.commit()
    return await onboarding_state(user, db)


# ---------------------------------------------------------------- submit and appeal


@router.post("/doctor/onboarding/submit")
async def submit(user: DoctorUser, db: DB):
    d = await _doctor(db, user)
    if not d or d.profile_status in ("in_review", "suspended"):
        raise HTTPException(409, "Nothing to submit right now")
    wps = await _workplaces(db, d.id)
    missing = _missing(d, wps, await _docs(db, d.id))
    if missing:
        raise HTTPException(
            422, "Before you submit: " + "; ".join(m[0].lower() + m[1:] for m in missing) + "."
        )
    if d.profile_status != "verified":
        d.profile_status = "in_review"
    d.submitted_at = now_local()
    for w in wps:
        if w.status in (WorkplaceStatus.needs_info, WorkplaceStatus.rejected):
            w.status = WorkplaceStatus.in_review
    await v.refresh_badge(db, d)
    await consent.grant(db, user.id, "doctor_terms")
    await audit(db, user.id, "doctor.submit", "doctor", d.id)
    await db.commit()
    return await onboarding_state(user, db)


@router.post("/doctor/onboarding/appeal")
async def appeal(body: dict, user: DoctorUser, db: DB):
    """Appeal a rejection. A different admin decides."""
    d = await _doctor(db, user)
    note = str(body.get("note", "")).strip()
    if not d or d.profile_status != "rejected":
        raise HTTPException(409, "Only a rejected profile can be appealed")
    if d.appealed_at:
        raise HTTPException(409, "You've already appealed. A second admin will review it.")
    if len(note) < 10:
        raise HTTPException(422, "Tell us briefly why the decision should change")
    d.appeal_note = note[:400]
    d.appealed_at = now_local()
    await audit(db, user.id, "doctor.appeal", "doctor", d.id)
    await db.commit()
    return await onboarding_state(user, db)


# ---------------------------------------------------------------- gate III: reception link (public)


@router.get("/workplace-confirm/{token}")
async def confirm_view(token: str, db: DB):
    w = await v.workplace_by_token(db, token)
    if not w:
        raise HTTPException(404, "This link isn't valid or has already been used")
    d = await db.scalar(select(Doctor).where(Doctor.id == w.doctor_id).options(selectinload(Doctor.user)))
    clinic = await db.get(Clinic, w.clinic_id)
    photo = await db.scalar(
        select(DoctorDocument).where(DoctorDocument.doctor_id == d.id, DoctorDocument.kind == "photo")
    )
    expired = w.confirm_expires_at and w.confirm_expires_at < now_local()
    return {
        "doctor": d.user.full_name,
        "registration_no": d.registration_no,
        "council": d.council,
        "photo": v.signed_url(photo) if photo else None,
        "facility": clinic.name,
        "status": "expired" if expired else w.confirm_status,
    }


@router.post("/workplace-confirm/{token}")
async def confirm_decide(token: str, body: dict, db: DB):
    w = await v.workplace_by_token(db, token)
    if not w or w.confirm_status != "sent":
        raise HTTPException(404, "This link isn't valid or has already been used")
    if w.confirm_expires_at and w.confirm_expires_at < now_local():
        w.confirm_status = "expired"
        await db.commit()
        raise HTTPException(410, "This link has expired. Ask the doctor to send a new one.")
    decision = body.get("decision")
    if decision not in ("approve", "decline"):
        raise HTTPException(422, "Choose approve or decline")
    w.confirm_status = "approved" if decision == "approve" else "declined"
    w.confirmed_at = now_local()
    w.confirmed_via = "link"
    w.confirm_token_hash = None  # single use
    w.dev_link = None
    d = await db.get(Doctor, w.doctor_id)
    await v.refresh_badge(db, d)
    await audit(db, None, f"facility.reception_{decision}", "workplace", w.id)
    clinic = await db.get(Clinic, w.clinic_id)
    await notify(
        db,
        d.user_id,
        "verified" if decision == "approve" else "back",
        f"{clinic.name} {'confirmed' if decision == 'approve' else 'did not confirm'} you work there",
        "" if decision == "approve" else "Check with the facility, or contact our team.",
        "/doctor/onboarding",
    )
    await db.commit()
    return {"status": w.confirm_status}


async def _may_open(doc: DoctorDocument, request: Request, response: Response, db: DB) -> bool:
    """Whether the person behind this request may open `doc` (SEC-04).

    Mirrors exactly who is handed these links in the first place, so no legitimate
    viewer loses access:

    * a platform admin -- any doctor (doctor review, admin.list_doctors);
    * a clinic admin -- doctors who practise at their clinic, the same scoping
      admin.list_doctors applies before it ever shows them a link;
    * the doctor the document belongs to (their own onboarding screen).

    An administrator still confined to MFA enrolment counts as nobody here, the same as
    on every other admin route.
    """
    admin = await optional_user("admin", request, response, db)
    if admin is not None:
        try:
            require_second_factor(admin)
        except HTTPException:
            admin = None
    if admin is not None:
        if admin.role == Role.super_admin:
            return True
        if admin.role == Role.clinic_admin and admin.clinic_id:
            at_clinic = await db.scalar(
                select(Practice.id)
                .where(Practice.doctor_id == doc.doctor_id, Practice.clinic_id == admin.clinic_id)
                .limit(1)
            )
            if at_clinic:
                return True

    doctor_user = await optional_user("doctor", request, response, db)
    if doctor_user is not None:
        own = await db.scalar(select(Doctor.id).where(Doctor.user_id == doctor_user.id))
        if own == doc.doctor_id:
            return True
    return False


@router.get("/files/{doc_id}")
async def get_file(doc_id: int, exp: int, sig: str, request: Request, response: Response, db: DB):
    """Private documents, through a short-lived signed link AND, for anything but a
    profile photo, the right person signed in.

    The link used to be the whole credential. It is signed with JWT_SECRET, so anyone
    holding that one value could mint a link for every sequential doc_id and download
    every doctor's government ID and registration certificates without an account
    (SEC-04). A leaked secret no longer gets them anywhere: signing in still needs a
    live server-side session, which the secret cannot produce. The signature stays,
    so a link cannot be shared beyond its 15 minutes even between signed-in staff.

    These links are opened from our own pages (an <a> or <img> on the same origin), so
    the browser sends the session cookie with them and nothing changes for the people
    who use them.

    With object storage the request is redirected to an equally short-lived presigned
    URL so the bytes never travel through this process (task P0-12). On local disk the
    file is streamed directly.
    """
    if not v.check_signature(doc_id, exp, sig):
        raise HTTPException(403, "This link has expired")
    doc = await db.get(DoctorDocument, doc_id)
    if not doc:
        raise HTTPException(404, "File not found")
    if doc.kind not in v.LINK_ONLY_KINDS and not await _may_open(doc, request, response, db):
        # 403 rather than 404: the signature already proved this link was issued.
        raise HTTPException(403, "Sign in to open this document")

    private = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}

    signed = await storage.direct_url(doc.storage_key, doc.filename)
    if signed:
        # 307 keeps the method; the target expires on its own schedule.
        return RedirectResponse(signed, status_code=307, headers=private)

    if not v.file_path(doc).exists():
        raise HTTPException(404, "File not found")
    return FileResponse(
        v.file_path(doc),
        media_type=doc.content_type,
        filename=doc.filename,
        headers=private,
        content_disposition_type="inline",
    )


# ---------------------------------------------------------------- doctor inbox


@router.get("/doctor/notifications")
async def doctor_notifications(user: DoctorUser, db: DB):
    return await inbox(db, user.id)


@router.post("/doctor/notifications/read")
async def doctor_notifications_read(user: DoctorUser, db: DB):
    await mark_all_read(db, user.id)
    await db.commit()
    return {"ok": True}
