"""When patients and doctors may join a video consult."""

from datetime import datetime, timedelta

from app.models import Appointment, AppointmentStatus, ConsultMode

JOIN_EARLY = timedelta(minutes=10)  # patient can enter the waiting room this early
JOIN_LATE = timedelta(minutes=60)  # ...and until this long after the slot ends
DOCTOR_NO_SHOW = timedelta(minutes=20)  # after this, the patient may cancel and rebook
LIVE = (AppointmentStatus.confirmed, AppointmentStatus.checked_in, AppointmentStatus.in_consult)


def window(a: Appointment, eta: datetime | None = None) -> tuple[datetime, datetime]:
    """When the video room is open for this appointment.

    Requires a scheduled time: a walk-in has start_at = NULL and cannot be a video
    consult, so callers must not reach here with neither a start time nor an ETA.
    """
    start = min(a.start_at, eta) if eta and a.start_at else (a.start_at or eta)
    end_base = a.end_at or a.start_at
    if start is None or end_base is None:
        raise ValueError(f"appointment {a.id} has no scheduled time, so it has no video join window")
    return start - JOIN_EARLY, end_base + JOIN_LATE


def doctor_no_show(a: Appointment, now: datetime) -> bool:
    return (
        a.mode == ConsultMode.video
        and a.status in LIVE
        and a.doctor_joined_at is None
        and a.start_at is not None
        and now > a.start_at + DOCTOR_NO_SHOW
    )


def video_state(a: Appointment, now: datetime, eta: datetime | None = None) -> dict | None:
    if a.mode != ConsultMode.video or not a.start_at:
        return None
    opens, closes = window(a, eta)
    return {
        "consented": a.video_consent_at is not None,
        "opens_at": opens.isoformat(),
        "closes_at": closes.isoformat(),
        "can_join": a.status in LIVE and opens <= now <= closes,
        "patient_joined": a.patient_joined_at is not None,
        "doctor_joined": a.doctor_joined_at is not None,
        "doctor_no_show": doctor_no_show(a, now),
    }
