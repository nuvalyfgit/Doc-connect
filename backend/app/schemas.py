from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(min_length=8, max_length=128)


class DoctorApplyIn(RegisterIn):
    specialty_id: int
    registration_no: str = Field(min_length=3, max_length=60)
    council: str = Field(default="", max_length=120)
    title: str = Field(default="", max_length=160)
    experience_years: int = Field(default=0, ge=0, le=70)


class ProfileIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    relation: Literal["self", "spouse", "child", "parent", "sibling", "other"] = "other"
    gender: Literal["male", "female", "other"] | None = None
    date_of_birth: date | None = None


class BookIn(BaseModel):
    practice_id: int
    start_at: datetime
    profile_id: int | None = None
    reason: str = Field(default="", max_length=300)
    # "doctor_link" when booked from the doctor's own page: zero commission.
    via: Literal["marketplace", "doctor_link"] = "marketplace"


class JoinWalkInIn(BaseModel):
    practice_id: int
    profile_id: int | None = None
    reason: str = Field(default="", max_length=300)


class WaitlistIn(BaseModel):
    practice_id: int
    latest_date: date
    profile_id: int | None = None


class AnnounceIn(BaseModel):
    practice_id: int
    kind: Literal["delay", "closed", "clear"]
    minutes: int = Field(default=0, ge=0, le=240)
    message: str = Field(default="", max_length=200)
    confirm: str = Field(default="", max_length=10)  # must be "CLOSE" to close the day


class CancelIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class StatusIn(BaseModel):
    action: Literal["check_in", "start", "complete", "no_show", "cancel", "undo"]


class WalkInIn(BaseModel):
    practice_id: int
    name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    reason: str = Field(default="", max_length=300)


class RuleIn(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time

    @field_validator("end_time")
    @classmethod
    def after_start(cls, v: time, info):
        start = info.data.get("start_time")
        if start and v <= start:
            raise ValueError("end_time must be after start_time")
        return v


class ScheduleIn(BaseModel):
    rules: list[RuleIn] = Field(max_length=50)
    slot_minutes: int | None = Field(default=None, ge=5, le=120)
    fee: int | None = Field(default=None, ge=0, le=100000)


class BlockIn(BaseModel):
    start_at: datetime
    end_at: datetime
    reason: str = Field(default="", max_length=120)


class MedicineIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    dosage: str = Field(default="", max_length=60)
    frequency: str = Field(default="", max_length=60)
    duration: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=200)


class PrescriptionIn(BaseModel):
    diagnosis: str = Field(default="", max_length=300)
    medicines: list[MedicineIn] = Field(default_factory=list, max_length=30)
    tests: list[str] = Field(default_factory=list, max_length=20)
    advice: str = Field(default="", max_length=2000)
    follow_up_date: date | None = None


class DoctorUpdateIn(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    bio: str | None = Field(default=None, max_length=2000)
    languages: list[str] | None = Field(default=None, max_length=10)
    experience_years: int | None = Field(default=None, ge=0, le=70)


class ClinicIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    address: str = Field(min_length=3, max_length=255)
    locality: str = Field(min_length=2, max_length=80)
    city: str = Field(min_length=2, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
    is_active: bool = True


class VerifyIn(BaseModel):
    status: Literal["verified", "rejected", "pending"]
    reason: str = Field(default="", max_length=300)


class OtpRequestIn(BaseModel):
    phone: str = Field(min_length=1, max_length=20)


class OtpVerifyIn(OtpRequestIn):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    full_name: str | None = Field(default=None, max_length=120)  # patients: asked once, for a new account


class IdentityIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    specialty_id: int
    registration_no: str = Field(min_length=3, max_length=60)
    council: str = Field(min_length=2, max_length=120)
    registration_year: int | None = Field(default=None, ge=1950, le=2100)
    hpr_id: str | None = Field(default=None, max_length=20)
    title: str = Field(min_length=2, max_length=160)  # qualifications, e.g. MBBS, MD (Dermatology)
    experience_years: int = Field(default=0, ge=0, le=70)
    gender: Literal["female", "male", "other"] | None = None
    languages: list[str] = Field(default_factory=list, max_length=10)
    bio: str = Field(default="", max_length=1000)


class WorkplaceIn(BaseModel):
    kind: Literal["own_clinic", "hospital", "visiting"]
    name: str = Field(min_length=3, max_length=160)
    address: str = Field(min_length=5, max_length=255)
    locality: str = Field(min_length=2, max_length=80)
    city: str = Field(min_length=2, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
    hfr_id: str | None = Field(default=None, max_length=20)
    official_email: str | None = Field(default=None, max_length=255)
    owner_phone: str | None = Field(default=None, max_length=20)
    proof_note: str = Field(default="", max_length=300)


class PracticeCreateIn(BaseModel):
    doctor_id: int
    clinic_id: int | None = None
    mode: Literal["in_clinic", "video"]
    fee: int = Field(ge=0, le=100000)
    slot_minutes: int = Field(default=15, ge=5, le=120)
