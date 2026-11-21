"""Eager-loading options, so async code never lazy-loads by accident."""

from sqlalchemy.orm import selectinload

from app.models import Appointment, Doctor, Practice

DOCTOR_OPTS = (
    selectinload(Doctor.user),
    selectinload(Doctor.specialty),
    selectinload(Doctor.practices).selectinload(Practice.clinic),
)

APPT_OPTS = (
    selectinload(Appointment.patient),
    selectinload(Appointment.practice).selectinload(Practice.clinic),
    selectinload(Appointment.doctor).selectinload(Doctor.user),
    selectinload(Appointment.doctor).selectinload(Doctor.specialty),
    selectinload(Appointment.prescription),
    selectinload(Appointment.review),
)
