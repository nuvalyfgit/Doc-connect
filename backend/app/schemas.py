from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    # No length here: services/passwords.validate owns the rule (10, or 12 for staff)
    # and words its refusal for a person. A schema minimum of 8 used to answer first,
    # with a different number and a machine message (product review 2.3).
    password: str = Field(min_length=1, max_length=128)


class DoctorApplyIn(RegisterIn):
    specialty_id: int
    registration_no: str = Field(min_length=3, max_length=60)
    council: str = Field(default="", max_length=120)
    title: str = Field(default="", max_length=160)
    experience_years: int = Field(default=0, ge=0, le=70)


class ProfileIn(BaseModel):
    """A family member a patient books for (product review 2.7)."""

    name: str = Field(min_length=2, max_length=120)
    relation: Literal["self", "spouse", "child", "parent", "sibling", "other"] = "other"
    gender: Literal["male", "female", "other"] | None = None
    date_of_birth: date | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Enter their name")
        return v

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v is None:
            return v
        if v > date.today():
            raise ValueError("Date of birth can't be in the future")
        if v.year < 1900:
            raise ValueError("Check the year of birth")
        return v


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


# What a person can plausibly measure, so a slip of the keyboard (pulse 720, weight
# 7000) is caught at the desk instead of printed on a prescription.
VITAL_RANGES: dict[str, tuple[float, float, str]] = {
    "bp_systolic": (50, 260, "Systolic blood pressure should be between 50 and 260 mmHg"),
    "bp_diastolic": (30, 160, "Diastolic blood pressure should be between 30 and 160 mmHg"),
    "pulse": (20, 250, "Pulse should be between 20 and 250 per minute"),
    "temperature_f": (90, 110, "Temperature should be between 90 and 110 °F"),
    "spo2": (50, 100, "SpO2 should be between 50 and 100%"),
    "resp_rate": (5, 60, "Breathing rate should be between 5 and 60 per minute"),
    "weight_kg": (0.5, 300, "Weight should be between 0.5 and 300 kg"),
    "height_cm": (30, 250, "Height should be between 30 and 250 cm"),
    "blood_sugar": (20, 600, "Blood sugar should be between 20 and 600 mg/dL"),
}


class VitalsIn(BaseModel):
    """Vitals taken at a visit (product review 3.6). All optional: record what was measured."""

    bp_systolic: int | None = None
    bp_diastolic: int | None = None
    pulse: int | None = None
    temperature_f: float | None = None
    spo2: int | None = None
    resp_rate: int | None = None
    weight_kg: float | None = None
    height_cm: float | None = None
    blood_sugar: int | None = None  # mg/dL
    sugar_timing: Literal["fasting", "random", "post_meal"] | None = None

    @model_validator(mode="after")
    def _plausible(self) -> "VitalsIn":
        for key, (low, high, message) in VITAL_RANGES.items():
            value = getattr(self, key)
            if value is not None and not low <= value <= high:
                raise ValueError(message)
        if (self.bp_systolic is None) != (self.bp_diastolic is None):
            raise ValueError("Enter both blood pressure numbers, like 120/80")
        if (
            self.bp_systolic is not None
            and self.bp_diastolic is not None
            and self.bp_systolic <= self.bp_diastolic
        ):
            raise ValueError("The first blood pressure number should be the higher one, like 120/80")
        if self.blood_sugar is None:
            self.sugar_timing = None
        for key in ("temperature_f", "weight_kg", "height_cm"):
            value = getattr(self, key)
            if value is not None:
                setattr(self, key, round(value, 1))
        return self


class PrescriptionIn(BaseModel):
    diagnosis: str = Field(default="", max_length=300)
    medicines: list[MedicineIn] = Field(default_factory=list, max_length=30)
    tests: list[str] = Field(default_factory=list, max_length=20)
    advice: str = Field(default="", max_length=2000)
    follow_up_date: date | None = None
    vitals: VitalsIn | None = None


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


class MfaVerifyIn(BaseModel):
    """Second half of an administrator sign-in (task P0-28). The code may be a TOTP
    code or a recovery code, so it is not constrained to 6 digits here."""

    mfa_token: str = Field(min_length=10, max_length=2048)
    code: str = Field(min_length=6, max_length=20)


class EmailCodeVerifyIn(BaseModel):
    """Finishes a sign-up, or an unverified sign-in, with the code that was emailed.
    The token came back from the step that sent the code; only that page holds it."""

    verification_token: str = Field(min_length=20, max_length=200)
    code: str = Field(min_length=6, max_length=12)


class EmailCodeResendIn(BaseModel):
    verification_token: str = Field(min_length=20, max_length=200)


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


class PracticeCreateIn(BaseModel):
    doctor_id: int
    clinic_id: int | None = None
    mode: Literal["in_clinic", "video"]
    fee: int = Field(ge=0, le=100000)
    slot_minutes: int = Field(default=15, ge=5, le=120)
