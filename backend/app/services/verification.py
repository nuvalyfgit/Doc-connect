"""Doctor verification: three gates, in order (Priyanka G, 18 Nov 2026).

I.   Profile   - is this a registered practitioner? (admin: central register,
                 then DigiLocker certificate, then state certificate + degree)
II.  Facility  - is the hospital or clinic real? (ROHINI, OGD list, certificate)
III. Workplace - does the facility's reception confirm the doctor works there?

A doctor gets the Verified badge, and becomes visible to patients, when gate I
is verified and at least one facility has passed gates II and III. Only those
facilities are bookable.
"""

import hashlib
import hmac
import secrets
import time
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Doctor, DoctorDocument, Practice, VerificationStatus, Workplace, WorkplaceStatus
from app.services import storage
from app.services.clock import now_local

settings = get_settings()

SYSTEMS = {
    "allopathy": {
        "label": "Allopathy (modern medicine)",
        "register": "NMC Indian Medical Register",
        "degree": "MBBS",
        "lookup": "https://www.nmc.org.in/information-desk/indian-medical-register/",
        "council": "{} Medical Council",
    },
    "dentistry": {
        "label": "Dentistry",
        "register": "DCI Dentists Register",
        "degree": "BDS",
        "lookup": "https://dciindia.gov.in/",
        "council": "{} State Dental Council",
    },
    "homoeopathy": {
        "label": "Homoeopathy",
        "register": "NCH Central Register of Homoeopathy",
        "degree": "BHMS",
        "lookup": "https://nchindia.gov.in/",
        "council": "{} Board of Homoeopathic Medicine",
    },
}
STATES = [
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
]
ROHINI_LOOKUP = "https://rohini.iib.gov.in/"
DIGILOCKER_PROMPT = (
    "Your registration number is still syncing with the central registry. Please upload your "
    "DigiLocker-verified State Council Registration Certificate for instant approval."
)
DOC_KINDS = {"gov_id", "photo", "digilocker_cert", "state_cert", "degree_cert", "facility_cert", "letterhead"}
TYPES = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}
LINK_TTL = timedelta(days=7)
LINK_REMIND = timedelta(hours=48)
MAX_SENDS = 3


def councils(system: str) -> list[str]:
    return [SYSTEMS[system]["council"].format(s) for s in STATES]


# ---------------------------------------------------------------- files


def _dir() -> Path:
    d = Path(settings.upload_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


async def save_upload(
    db: AsyncSession, doctor_id: int, kind: str, f: UploadFile, workplace_id: int | None = None
) -> DoctorDocument:
    if kind not in DOC_KINDS:
        raise HTTPException(422, "Unknown document type")
    ext = TYPES.get(f.content_type or "")
    if not ext or (kind == "photo" and ext == ".pdf"):
        raise HTTPException(
            422, "Upload a JPG or PNG photo" if kind == "photo" else "Upload a PDF, JPG or PNG file"
        )
    data = await f.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(422, f"Files must be under {settings.max_upload_mb} MB")
    head = data[:8]
    if not (head.startswith(b"%PDF") or head.startswith(b"\xff\xd8") or head.startswith(b"\x89PNG")):
        raise HTTPException(422, "That file doesn't look like a PDF, JPG or PNG")
    # Opaque key: never derived from the uploaded filename, so a hostile name cannot
    # escape the prefix or overwrite another doctor's document.
    key = uuid.uuid4().hex + ext
    # Tasks P0-12 and P0-13: object storage when configured, and never blocking I/O on
    # the event loop either way.
    await storage.put(key, data, f.content_type or "application/octet-stream")
    # One current file per kind (per facility for facility documents)
    for old in await db.scalars(
        select(DoctorDocument).where(
            DoctorDocument.doctor_id == doctor_id,
            DoctorDocument.kind == kind,
            DoctorDocument.workplace_id == workplace_id,
        )
    ):
        await db.delete(old)
    doc = DoctorDocument(
        doctor_id=doctor_id,
        workplace_id=workplace_id,
        kind=kind,
        filename=(f.filename or key)[:200],
        content_type=f.content_type,
        size=len(data),
        storage_key=key,
    )
    db.add(doc)
    await db.flush()
    return doc


# How long a document link stays valid. Enforced when a link is CHECKED, not just when
# one is made: before SEC-04 the server accepted any future `exp`, so a forged link
# could be valid until 2100.
LINK_MINUTES = 15
# Allowance for clock drift between the process that made the link and the one checking.
_LINK_SKEW_SECONDS = 60

# Document kinds a signed link alone may open, with nobody signed in.
#
# Only the profile photo, and only because of one legitimate caller: the workplace
# confirmation page (/confirm/{token}) shows it to a clinic receptionist, who has no
# account, so they can recognise the doctor they are vouching for. Everything else --
# government ID, registration and degree certificates, facility documents -- also
# needs the right person signed in (routers/onboarding.py:get_file). A photo is the
# least sensitive thing a doctor uploads, and it is already shown to people outside
# the platform by design.
LINK_ONLY_KINDS = frozenset({"photo"})


def _sig(doc_id: int, exp: int) -> str:
    return hmac.new(
        settings.jwt_secret.encode(), f"file:{doc_id}:{exp}".encode(), hashlib.sha256
    ).hexdigest()[:32]


def signed_url(doc: DoctorDocument, minutes: int = LINK_MINUTES) -> str:
    exp = int(time.time()) + min(minutes, LINK_MINUTES) * 60
    return f"/api/files/{doc.id}?exp={exp}&sig={_sig(doc.id, exp)}"


def check_signature(doc_id: int, exp: int, sig: str) -> bool:
    now = time.time()
    if not now < exp <= now + LINK_MINUTES * 60 + _LINK_SKEW_SECONDS:
        return False
    return hmac.compare_digest(sig, _sig(doc_id, exp))


def file_path(doc: DoctorDocument) -> Path:
    """Local backend only. Prefer storage.get()/storage.direct_url()."""
    return _dir() / doc.storage_key


def doc_out(d: DoctorDocument, with_url: bool = True) -> dict:
    return {
        "id": d.id,
        "kind": d.kind,
        "filename": d.filename,
        "content_type": d.content_type,
        "uploaded_at": d.uploaded_at.isoformat(),
        "url": signed_url(d) if with_url else None,
    }


# ---------------------------------------------------------------- gate III link


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def send_confirmation(db: AsyncSession, w: Workplace, doctor: Doctor, doctor_name: str) -> None:
    """Single-use link to the facility's reception. No SMS/WhatsApp provider yet: in test mode the link is shown."""
    if w.confirm_status == "approved":
        return
    if w.confirm_sends >= MAX_SENDS:
        raise HTTPException(
            429, f"The link has been sent {MAX_SENDS} times. Ask the admin team to confirm by phone."
        )
    token = secrets.token_urlsafe(24)
    now = now_local()
    w.confirm_token_hash = _hash(token)
    w.confirm_expires_at = now + LINK_TTL
    w.confirm_sent_at = now
    w.confirm_reminded_at = None
    w.confirm_sends += 1
    w.confirm_status = "sent"
    link = f"/confirm/{token}"
    w.dev_link = link if get_settings().otp_dev_echo else None
    await _email_reception(db, w, doctor_name, link)
    # Task P0-27: this used to log the doctor's name and registration number together
    # with the facility's reception phone and email. Only the ids are logged now; the
    # message itself is assembled by the SMS/WhatsApp sender when task P3-04 lands.
    from app.services.notify import log

    log.info(
        "workplace confirmation queued: workplace=%s doctor=%s send=%s", w.id, doctor.id, w.confirm_sends
    )


def link_channel(w: Workplace) -> str:
    """How the reception's link travels (product review 3.1). No SMS provider is
    connected yet, so a phone number alone reaches nobody: "email" when there is a
    reception email and mail is set up, "test" when the link is shown on screen
    (development), else "none"."""
    s = get_settings()  # per call, not the import-time copy: tests and reloads swap it
    if w.reception_email and s.email_configured:
        return "email"
    return "test" if s.otp_dev_echo else "none"


def _one_line(text: str) -> str:
    return " ".join((text or "").split())


async def _email_reception(db: AsyncSession, w: Workplace, doctor_name: str, link: str) -> None:
    """Email the confirmation link to the facility's reception, if it gave an email
    (product review 3.1). SMS waits for a provider; this works today. A failed send is
    logged, not raised: the doctor can resend, and our team can confirm by phone."""
    if link_channel(w) != "email":
        return
    from app.models import Clinic
    from app.services import mailer
    from app.services.notify import log

    clinic = await db.get(Clinic, w.clinic_id)
    facility = _one_line(clinic.name if clinic else "your facility")
    doctor = _one_line(doctor_name)
    days = LINK_TTL.days
    address = f", {_one_line(clinic.address)}" if clinic and clinic.address else ""
    text = "\n".join(
        [
            "Hello,",
            "",
            f"{doctor} has listed {facility}{address} as a place where they see patients on "
            "NuvaLyf DocConnect, and gave this email address as the facility's reception or "
            "admin contact.",
            "",
            "Before patients can book them there, the facility needs to confirm it. Please "
            "open this link and choose Confirm or Decline:",
            "",
            f"{get_settings().public_origin}{link}",
            "",
            f"The link works once and expires in {days} days. If you don't know this doctor, "
            "choose Decline, or ignore this email.",
            "",
            "NuvaLyf DocConnect",
            "",
        ]
    )
    try:
        await mailer.send(w.reception_email or "", f"Please confirm: does {doctor} work at {facility}?", text)
    except (mailer.MailFailed, mailer.MailNotConfigured) as e:
        log.warning("reception confirmation email not sent: workplace=%s (%s)", w.id, e)


async def workplace_by_token(db: AsyncSession, token: str) -> Workplace | None:
    return await db.scalar(select(Workplace).where(Workplace.confirm_token_hash == _hash(token)))


# ---------------------------------------------------------------- badge


def facility_ok(w: Workplace) -> bool:
    return w.status == WorkplaceStatus.verified and w.confirm_status == "approved"


async def refresh_badge(db: AsyncSession, d: Doctor) -> None:
    """Recompute patient visibility after any gate changes."""
    wps = list(await db.scalars(select(Workplace).where(Workplace.doctor_id == d.id)))
    for w in wps:
        p = await db.get(Practice, w.practice_id)
        if p is None:
            # A workplace must always point at a live practice; if it does not, the
            # badge cannot be recomputed and silently skipping would leave the doctor
            # invisible with no explanation.
            raise RuntimeError(f"workplace {w.id} references missing practice {w.practice_id}")
        p.is_active = d.profile_status == "verified" and facility_ok(w)
        if p.is_active:
            from app.models import Clinic

            clinic = await db.get(Clinic, w.clinic_id)
            if clinic is None:
                raise RuntimeError(f"workplace {w.id} references missing clinic {w.clinic_id}")
            clinic.is_active = True
    if d.profile_status == "suspended":
        d.verification_status = VerificationStatus.suspended
    elif d.profile_status == "rejected":
        d.verification_status = VerificationStatus.rejected
    elif d.profile_status == "verified" and any(facility_ok(w) for w in wps):
        if d.verification_status != VerificationStatus.verified:
            d.verified_at = now_local()
        d.verification_status = VerificationStatus.verified
    elif d.profile_status in (None, "draft"):
        d.verification_status = VerificationStatus.onboarding
    else:
        d.verification_status = VerificationStatus.pending
