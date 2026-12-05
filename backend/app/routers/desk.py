"""Front desk: a receptionist who runs a doctor's line (product review 4.1).

Three routers:

* `invite_router` (/api/auth/desk/invite/...): open the emailed invitation and accept it.
  The link was sent to the address, so following it proves the address: no code step.
* `staff_router` (/api/doctor/desk): the doctor invites, lists and removes their desk staff.
* `router` (/api/desk): what a receptionist can do, and nothing else -- today's line,
  walk-ins, marking arrivals / no-shows / cancellations (with undo), and a running-late
  notice. Not: calling patients in, closing the day, schedules, prescriptions, history.

Every desk action goes through the doctor's own endpoint function, so the rules (no-show
grace, undo window, closed day, notifications) are the same ones, and `audit.on_behalf`
makes the audit trail name the receptionist, not the doctor.

The whole feature sits behind the `reception_desk` flag, off by default.
"""

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.deps import DB, CurrentDoctor, _user_for
from app.models import Appointment, ConsultMode, DeskMember, Doctor, Practice, Role, User
from app.routers import doctor as doctor_api
from app.schemas import AnnounceIn, StatusIn, WalkInIn
from app.security import hash_password, verify_password
from app.serializers import iso, practice_out, queue_out, user_out
from app.services import features, mailer, passwords, sessions
from app.services.audit import audit, on_behalf
from app.services.clock import now_local, today_local
from app.services.notify import log
from app.services.queue import queue_state
from app.services.ratelimit import limit

FLAG = "reception_desk"
INVITE_TTL = timedelta(days=7)
MAX_STAFF = 5  # live invitations plus active members, per doctor

GONE = "This invitation has expired or was withdrawn. Ask the doctor to send a new one."
NOT_YOUR_DESK = "You don't run this doctor's desk"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _flag_on() -> None:
    features.require(FLAG)


# ---------------------------------------------------------------- the doctor's side

staff_router = APIRouter(prefix="/api/doctor/desk", tags=["desk"])


class InviteIn(BaseModel):
    email: EmailStr


def _member_out(m: DeskMember, user: User | None) -> dict:
    now = now_local()
    if m.accepted_at:
        state = "active"
    elif m.expires_at and m.expires_at < now:
        state = "expired"
    else:
        state = "invited"
    return {
        "id": m.id,
        "email": m.email,
        "name": user.full_name if user else None,
        "status": state,
        "invited_at": iso(m.invited_at),
        "accepted_at": iso(m.accepted_at),
    }


async def _staff(db, doctor_id: int) -> list[dict]:
    rows = (
        await db.execute(
            select(DeskMember, User)
            .outerjoin(User, User.id == DeskMember.user_id)
            .where(DeskMember.doctor_id == doctor_id, DeskMember.revoked_at.is_(None))
            .order_by(DeskMember.invited_at)
        )
    ).all()
    return [_member_out(m, u) for m, u in rows]


@staff_router.get("")
async def list_staff(doctor: CurrentDoctor, db: DB):
    return {"available": features.enabled(FLAG), "staff": await _staff(db, doctor.id)}


async def _send_invite(m: DeskMember, doctor_name: str) -> str | None:
    """Email the invitation with a fresh token. Returns the link only in development
    without SMTP (as sign-up codes do); raises 503 if it can't be delivered."""
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    m.token_hash = _hash(token)
    m.expires_at = now_local() + INVITE_TTL
    link = f"{settings.public_origin}/desk/join?token={token}"
    if not settings.email_configured:
        if settings.otp_dev_echo:
            return link
        raise HTTPException(503, "Email isn't set up on this server yet, so invitations can't be sent.")
    doctor = " ".join(doctor_name.split())
    text = "\n".join(
        [
            "Hello,",
            "",
            f"{doctor} has invited you to run their front desk on NuvaLyf DocConnect: today's "
            "patient line, walk-ins and arrivals. You won't see prescriptions or medical records.",
            "",
            "Open this link to accept and set your password:",
            "",
            link,
            "",
            f"The link expires in {INVITE_TTL.days} days. If you weren't expecting this, ignore this email.",
            "",
            "NuvaLyf DocConnect",
            "",
        ]
    )
    try:
        await mailer.send(m.email, f"{doctor} invited you to their front desk", text)
    except (mailer.MailFailed, mailer.MailNotConfigured) as e:
        log.warning("desk invitation email not sent: member=%s (%s)", m.id, e)
        raise HTTPException(
            503, "We couldn't send the email just now. Please try again in a minute."
        ) from None
    return None


@staff_router.post("", status_code=201, dependencies=[Depends(limit("desk_invite", 20, 3600))])
async def invite(body: InviteIn, doctor: CurrentDoctor, db: DB):
    _flag_on()
    email = body.email.lower()
    live = list(
        await db.scalars(
            select(DeskMember).where(DeskMember.doctor_id == doctor.id, DeskMember.revoked_at.is_(None))
        )
    )
    if any(m.email == email for m in live):
        raise HTTPException(
            409, "You've already invited this address. Use Resend if the email didn't arrive."
        )
    if len(live) >= MAX_STAFF:
        raise HTTPException(409, f"A desk can have up to {MAX_STAFF} people. Remove someone first.")
    existing = await db.scalar(select(User).where(func.lower(User.email) == email))
    if existing and existing.role != Role.receptionist:
        # A patient or doctor account can't double as a desk login: separate portals,
        # separate people. Saying so is no leak to a doctor who already typed the address.
        raise HTTPException(
            409, "That email already has a NuvaLyf account. Ask your receptionist for a separate work email."
        )
    m = DeskMember(doctor_id=doctor.id, email=email)
    db.add(m)
    await db.flush()
    dev_link = await _send_invite(m, doctor.user.full_name)
    await audit(db, doctor.user_id, "desk.invite", "desk_member", m.id, {"email": email})
    await db.commit()
    out: dict = {"staff": await _staff(db, doctor.id)}
    if dev_link:
        out["dev_link"] = dev_link
    return out


async def _own_member(db, doctor_id: int, member_id: int) -> DeskMember:
    m = await db.get(DeskMember, member_id)
    if not m or m.doctor_id != doctor_id or m.revoked_at:
        raise HTTPException(404, "Not found")
    return m


@staff_router.post("/{member_id}/resend", dependencies=[Depends(limit("desk_invite", 20, 3600))])
async def resend(member_id: int, doctor: CurrentDoctor, db: DB):
    _flag_on()
    m = await _own_member(db, doctor.id, member_id)
    if m.accepted_at:
        raise HTTPException(409, "They've already joined")
    dev_link = await _send_invite(m, doctor.user.full_name)
    await db.commit()
    out: dict = {"staff": await _staff(db, doctor.id)}
    if dev_link:
        out["dev_link"] = dev_link
    return out


@staff_router.delete("/{member_id}")
async def remove(member_id: int, doctor: CurrentDoctor, db: DB):
    m = await _own_member(db, doctor.id, member_id)
    m.revoked_at = now_local()
    m.token_hash = None
    if m.user_id:
        still = await db.scalar(
            select(DeskMember.id).where(
                DeskMember.user_id == m.user_id,
                DeskMember.id != m.id,
                DeskMember.accepted_at.is_not(None),
                DeskMember.revoked_at.is_(None),
            )
        )
        if not still:
            # No desk left to run: end their sessions now, not at the next request.
            await sessions.revoke_all(db, m.user_id, "desk_removed")
    await audit(db, doctor.user_id, "desk.remove", "desk_member", m.id, {"email": m.email})
    await db.commit()
    return {"staff": await _staff(db, doctor.id)}


# ---------------------------------------------------------------- accepting an invitation

invite_router = APIRouter(prefix="/api/auth/desk/invite", tags=["desk"])


class TokenIn(BaseModel):
    token: str = Field(max_length=100)


class AcceptIn(TokenIn):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str = Field(max_length=200)


async def _pending(db, token: str) -> tuple[DeskMember, Doctor]:
    m = await db.scalar(select(DeskMember).where(DeskMember.token_hash == _hash(token)))
    if not m or m.revoked_at or m.accepted_at or not m.expires_at or m.expires_at < now_local():
        raise HTTPException(404, GONE)
    doctor = await db.scalar(
        select(Doctor).where(Doctor.id == m.doctor_id).options(selectinload(Doctor.user))
    )
    if not doctor:
        raise HTTPException(404, GONE)
    return m, doctor


@invite_router.post("/check", dependencies=[Depends(limit("desk_accept", 30, 3600))])
async def check_invite(body: TokenIn, db: DB):
    _flag_on()
    m, doctor = await _pending(db, body.token)
    has_account = bool(await db.scalar(select(User.id).where(func.lower(User.email) == m.email)))
    return {"email": m.email, "doctor_name": doctor.user.full_name, "has_account": has_account}


@invite_router.post("/accept", dependencies=[Depends(limit("desk_accept", 30, 3600))])
async def accept_invite(body: AcceptIn, request: Request, response: Response, db: DB):
    _flag_on()
    from app.routers.auth import start_session

    m, doctor = await _pending(db, body.token)
    user = await db.scalar(select(User).where(func.lower(User.email) == m.email))
    if user:
        # Already runs another doctor's desk: their existing password links this one too.
        if user.role != Role.receptionist:
            raise HTTPException(409, "That email already has a NuvaLyf account that isn't a desk account.")
        if not user.is_active or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Wrong password for this desk account")
    else:
        if not body.full_name:
            raise HTTPException(422, "Enter your name")
        await passwords.validate(body.password, staff=True)
        user = User(
            email=m.email,
            full_name=" ".join(body.full_name.split()),
            password_hash=hash_password(body.password),
            role=Role.receptionist,
            # The invitation went to this address and was opened from it.
            email_verified_at=now_local(),
        )
        db.add(user)
        await db.flush()
    m.user_id = user.id
    m.accepted_at = now_local()
    m.token_hash = None
    await audit(db, user.id, "desk.joined", "desk_member", m.id, {"doctor_id": doctor.id})
    await start_session(db, user, "desk", request, response)
    return {"user": user_out(user)}


# ---------------------------------------------------------------- the receptionist's side

_desk_session = _user_for("desk")


async def current_desk_user(user: Annotated[User, Depends(_desk_session)]) -> User:
    _flag_on()
    return user


DeskUser = Annotated[User, Depends(current_desk_user)]

router = APIRouter(prefix="/api/desk", tags=["desk"])


async def _doctor_for(db, user: User, doctor_id: int) -> Doctor:
    linked = await db.scalar(
        select(DeskMember.id).where(
            DeskMember.user_id == user.id,
            DeskMember.doctor_id == doctor_id,
            DeskMember.accepted_at.is_not(None),
            DeskMember.revoked_at.is_(None),
        )
    )
    if not linked:
        raise HTTPException(403, NOT_YOUR_DESK)
    doctor = await db.scalar(
        select(Doctor)
        .where(Doctor.id == doctor_id)
        .options(selectinload(Doctor.user), selectinload(Doctor.specialty))
    )
    if not doctor:
        raise HTTPException(403, NOT_YOUR_DESK)
    return doctor


async def _clinic_practices(db, doctor_id: int) -> list[Practice]:
    return [
        p
        for p in await doctor_api._practices(db, doctor_id)
        if p.is_active and p.mode == ConsultMode.in_clinic
    ]


@router.get("/me")
async def desk_me(user: DeskUser, db: DB):
    rows = list(
        await db.scalars(
            select(Doctor)
            .join(DeskMember, DeskMember.doctor_id == Doctor.id)
            .where(
                DeskMember.user_id == user.id,
                DeskMember.accepted_at.is_not(None),
                DeskMember.revoked_at.is_(None),
            )
            .options(selectinload(Doctor.user), selectinload(Doctor.specialty))
            .order_by(DeskMember.accepted_at)
        )
    )
    return {
        "user": user_out(user),
        "doctors": [
            {
                "id": d.id,
                "name": d.user.full_name,
                "specialty": d.specialty.name if d.specialty else None,
                "practices": [practice_out(p) for p in await _clinic_practices(db, d.id)],
            }
            for d in rows
        ],
    }


async def _queue(db, doctor: Doctor, practice_id: int | None) -> dict:
    practices = await _clinic_practices(db, doctor.id)
    if not practices:
        return {"doctor_id": doctor.id, "practices": [], "practice": None, "queue": None}
    if practice_id is not None and not any(p.id == practice_id for p in practices):
        raise HTTPException(403, NOT_YOUR_DESK)
    practice = next((p for p in practices if p.id == practice_id), practices[0])
    q = await queue_state(db, practice, today_local())
    return {
        "doctor_id": doctor.id,
        "practices": [practice_out(p) for p in practices],
        "practice": practice_out(practice),
        "queue": queue_out(q),
    }


@router.get("/queue")
async def desk_queue(user: DeskUser, db: DB, doctor_id: int, practice_id: int | None = None):
    return await _queue(db, await _doctor_for(db, user, doctor_id), practice_id)


class DeskWalkInIn(WalkInIn):
    doctor_id: int


@router.post("/walk-ins", status_code=201)
async def desk_walk_in(body: DeskWalkInIn, user: DeskUser, db: DB):
    doctor = await _doctor_for(db, user, body.doctor_id)
    with on_behalf(user.id):
        await doctor_api.add_walk_in(WalkInIn(**body.model_dump(exclude={"doctor_id"})), doctor, db)
        await audit(db, doctor.user_id, "desk.walk_in", "practice", body.practice_id, {"name": body.name})
        await db.commit()
    return await _queue(db, doctor, body.practice_id)


class DeskStatusIn(BaseModel):
    # Not "start" or "complete": calling a patient in and finishing a consult are the
    # doctor's. Cancelling is here because the desk takes the phone calls.
    action: Literal["check_in", "no_show", "cancel", "undo"]


@router.post("/appointments/{appointment_id}/status")
async def desk_status(appointment_id: int, body: DeskStatusIn, user: DeskUser, db: DB):
    a = await db.get(Appointment, appointment_id)
    practice = await db.get(Practice, a.practice_id) if a else None
    if not a or not practice:
        raise HTTPException(404, "Not found")
    doctor = await _doctor_for(db, user, practice.doctor_id)
    if practice.mode != ConsultMode.in_clinic:
        raise HTTPException(403, "The desk handles in-clinic visits only")
    with on_behalf(user.id):
        await doctor_api.change_status(appointment_id, StatusIn(action=body.action), doctor, db)
    return await _queue(db, doctor, practice.id)


class DeskAnnounceIn(BaseModel):
    doctor_id: int
    practice_id: int
    # Closing the whole day cancels everyone's visit: that stays with the doctor.
    kind: Literal["delay", "clear"]
    minutes: int = Field(default=0, ge=0, le=240)
    message: str = Field(default="", max_length=200)


@router.post("/queue/announce")
async def desk_announce(body: DeskAnnounceIn, user: DeskUser, db: DB):
    doctor = await _doctor_for(db, user, body.doctor_id)
    if not any(p.id == body.practice_id for p in await _clinic_practices(db, doctor.id)):
        raise HTTPException(403, NOT_YOUR_DESK)
    with on_behalf(user.id):
        await doctor_api.announce(
            AnnounceIn(
                practice_id=body.practice_id, kind=body.kind, minutes=body.minutes, message=body.message
            ),
            doctor,
            db,
        )
        await audit(db, doctor.user_id, "desk.notice", "practice", body.practice_id, {"kind": body.kind})
        await db.commit()
    return await _queue(db, doctor, body.practice_id)
