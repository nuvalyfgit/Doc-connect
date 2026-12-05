"""ORM -> JSON shapes shared by all routers."""

from app.models import Appointment, Clinic, Doctor, Practice, Prescription, User
from app.services.doctor_stats import DoctorStats
from app.services.queue import NO_SHOW_GRACE, QueueState


def iso(v):
    return v.isoformat() if v else None


def user_out(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "phone": u.phone,
        "full_name": u.full_name,
        "role": u.role.value,
        "clinic_id": u.clinic_id,
        # Task P0-15. Placeholder addresses from OTP-only signup can never be verified,
        # so they are reported as such rather than as "pending".
        "email_verified": u.email_verified_at is not None,
        "email_placeholder": u.email.endswith(".invalid"),
    }


def clinic_out(c: Clinic | None) -> dict | None:
    if not c:
        return None
    return {
        "id": c.id,
        "name": c.name,
        "address": c.address,
        "locality": c.locality,
        "city": c.city,
        "phone": c.phone,
        "is_active": c.is_active,
        # Set by the doctor (review 2.1); lets a patient's browser estimate travel time.
        "latitude": c.latitude,
        "longitude": c.longitude,
    }


def practice_out(p: Practice) -> dict:
    return {
        "id": p.id,
        "mode": p.mode.value,
        "fee": p.fee,
        "slot_minutes": p.slot_minutes,
        "is_active": p.is_active,
        "clinic": clinic_out(p.clinic),
    }


def doctor_out(d: Doctor, stats: DoctorStats | None = None) -> dict:
    s = stats or DoctorStats()
    return {
        "id": d.id,
        "slug": d.slug,
        "name": d.user.full_name,
        "title": d.title,
        "specialty": {"id": d.specialty.id, "name": d.specialty.name, "slug": d.specialty.slug},
        "experience_years": d.experience_years,
        "gender": d.gender,
        "bio": d.bio,
        "languages": d.languages or [],
        "registration_no": d.registration_no,
        "council": d.council,
        "verification_status": d.verification_status.value,
        "rating": s.rating,
        "review_count": s.review_count,
        "on_time_pct": s.on_time_pct,
        "patients_seen": s.patients_seen,
    }


def vitals_out(v: dict | None) -> dict:
    """Recorded vitals plus BMI, worked out here so every screen shows the same number."""
    out = dict(v or {})
    weight, height = out.get("weight_kg"), out.get("height_cm")
    if weight and height:
        out["bmi"] = round(weight / (height / 100) ** 2, 1)
    return out


def prescription_out(rx: Prescription | None) -> dict | None:
    if not rx:
        return None
    return {
        "diagnosis": rx.diagnosis,
        "medicines": rx.medicines or [],
        "tests": rx.tests or [],
        "advice": rx.advice,
        "follow_up_date": iso(rx.follow_up_date),
        "vitals": vitals_out(rx.vitals),
        "status": rx.status,
        "version": rx.version,
        "finalized_at": iso(rx.finalized_at),
        "updated_at": iso(rx.updated_at),
    }


def appointment_out(a: Appointment, *, with_doctor: bool = True) -> dict:
    out = {
        "id": a.id,
        "code": a.code,
        "status": a.status.value,
        "mode": a.mode.value,
        "source": a.source.value,
        "channel": a.channel.value,
        "commission": a.commission,
        "cancel_reason": a.cancel_reason,
        "patient_joined_video": a.patient_joined_at is not None,
        "visit_date": iso(a.visit_date),
        "start_at": iso(a.start_at),
        "end_at": iso(a.end_at),
        "token_no": a.token_no,
        "fee": a.fee,
        "reason": a.reason,
        "checked_in_at": iso(a.checked_in_at),
        "started_at": iso(a.started_at),
        "completed_at": iso(a.completed_at),
        "cancelled_at": iso(a.cancelled_at),
        "patient": {"id": a.patient.id, "name": a.patient.name, "relation": a.patient.relation},
        "clinic": clinic_out(a.practice.clinic) if a.practice else None,
        "practice_id": a.practice_id,
        "has_prescription": a.prescription is not None,
        "review": {"rating": a.review.rating, "comment": a.review.comment} if a.review else None,
    }
    if with_doctor:
        out["doctor"] = {
            "id": a.doctor.id,
            "name": a.doctor.user.full_name,
            "specialty": a.doctor.specialty.name,
            "title": a.doctor.title,
        }
    return out


def queue_out(q: QueueState) -> dict:
    return {
        "practice_id": q.practice_id,
        "visit_date": iso(q.visit_date),
        "started": bool(q.session and q.session.started_at),
        "started_at": iso(q.session.started_at) if q.session else None,
        "ended": bool(q.session and q.session.ended_at),
        "closed": bool(q.session and q.session.closed_at),
        "notice": q.session.notice if q.session else None,
        "paused_until": iso(q.session.paused_until) if q.session else None,
        "notice_active": q.notice_active,
        "planned_start": iso(q.planned_start),
        "delay_minutes": q.delay_minutes,
        "avg_consult_minutes": q.avg_consult_minutes,
        "now_serving": (
            {
                "id": q.now_serving.id,
                "token_no": q.now_serving.token_no,
                "name": q.now_serving.patient.name,
                "started_at": iso(q.now_serving.started_at),
                "reason": q.now_serving.reason,
            }
            if q.now_serving
            else None
        ),
        "waiting": [
            {
                "id": e.appointment.id,
                "token_no": e.appointment.token_no,
                "name": e.appointment.patient.name,
                "status": e.appointment.status.value,
                "source": e.appointment.source.value,
                "start_at": iso(e.appointment.start_at),
                "reason": e.appointment.reason,
                "position": e.position,
                "eta": iso(e.eta),
                "undo_until": iso(e.appointment.undo_until),
                "no_show_from": iso(e.appointment.start_at + NO_SHOW_GRACE)
                if e.appointment.start_at
                else None,
            }
            for e in q.waiting
        ],
        "undoable": [
            {"id": a.id, "token_no": a.token_no, "name": a.patient.name, "undo_until": iso(a.undo_until)}
            for a in q.undoable
        ],
        "done_count": len(q.done),
    }


def rx_fields(rx: Prescription) -> dict:
    return {
        "diagnosis": rx.diagnosis,
        "medicines": rx.medicines or [],
        "tests": rx.tests or [],
        "advice": rx.advice,
        "follow_up_date": iso(rx.follow_up_date),
        "vitals": rx.vitals or {},
    }


def shared_prescription(rx: Prescription | None, last_shared: dict | None) -> dict | None:
    """What the patient sees: the current prescription if it's shared, else the last shared version."""
    if not rx:
        return None
    if rx.status == "final":
        return prescription_out(rx)
    if rx.version and last_shared:
        return {
            **last_shared,
            "vitals": vitals_out(last_shared.get("vitals")),  # versions shared before 3.6 have none
            "status": "final",
            "version": rx.version,
            "finalized_at": iso(rx.finalized_at),
            "updated_at": iso(rx.finalized_at),
        }
    return None
