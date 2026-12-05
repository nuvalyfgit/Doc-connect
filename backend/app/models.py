"""Database models.

Times: every clinic datetime is a naive local wall-clock time in
`settings.timezone` (Asia/Kolkata). One country, one zone, no surprises.
"""

import enum
from datetime import date, datetime, time

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _enum(e: type[enum.Enum]) -> Enum:
    return Enum(e, native_enum=False, length=20, values_callable=lambda x: [m.value for m in x])


class Role(str, enum.Enum):
    patient = "patient"
    doctor = "doctor"
    clinic_admin = "clinic_admin"
    super_admin = "super_admin"
    # Front desk for one or more doctors (product review 4.1): today's line, walk-ins,
    # arrivals. Never prescriptions or history. Behind the `reception_desk` flag.
    receptionist = "receptionist"


class VerificationStatus(str, enum.Enum):
    onboarding = "onboarding"  # filling in the sign-up steps, nothing submitted yet
    pending = "pending"  # submitted, at least one gate still open
    suspended = "suspended"  # registration lapsed or other problem: hidden from patients
    verified = "verified"
    rejected = "rejected"


class ConsultMode(str, enum.Enum):
    in_clinic = "in_clinic"
    video = "video"


class AppointmentStatus(str, enum.Enum):
    confirmed = "confirmed"
    checked_in = "checked_in"
    in_consult = "in_consult"
    completed = "completed"
    cancelled = "cancelled"
    no_show = "no_show"


class AppointmentSource(str, enum.Enum):
    online = "online"
    walk_in = "walk_in"


class BookingChannel(str, enum.Enum):
    """Where the patient came from. Decides the platform commission."""

    marketplace = "marketplace"  # found the doctor through our search: commission applies
    doctor_link = "doctor_link"  # came through the doctor's own link or QR: zero commission
    clinic = "clinic"  # walk-in or QR check-in at the clinic: zero commission


class WaitlistStatus(str, enum.Enum):
    active = "active"
    booked = "booked"
    removed = "removed"


ACTIVE_STATUSES = (
    AppointmentStatus.confirmed,
    AppointmentStatus.checked_in,
    AppointmentStatus.in_consult,
)


def _now() -> datetime:
    from app.services.clock import now_local

    return now_local()


class TimestampMixin:
    # Python-side default: local clinic time, like every other timestamp here
    # (a DB server_default would be UTC and break walk-in ordering).
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Set for clinic_admin users: the clinic they manage.
    clinic_id: Mapped[int | None] = mapped_column(ForeignKey("clinics.id"))
    # Email ownership (task P0-15). NULL = unverified.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Second factor, required of administrators (task P0-28).
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime)

    doctor: Mapped["Doctor | None"] = relationship(back_populates="user", uselist=False)
    profiles: Mapped[list["PatientProfile"]] = relationship(back_populates="user")


class PatientProfile(TimestampMixin, Base):
    """A person who gets treated. One account can book for the whole family."""

    __tablename__ = "patient_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL for walk-in patients added at the front desk without an account.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))
    relation: Mapped[str] = mapped_column(String(20), default="self")
    gender: Mapped[str | None] = mapped_column(String(10))
    date_of_birth: Mapped[date | None] = mapped_column(Date)

    user: Mapped[User] = relationship(back_populates="profiles")


class Specialty(Base):
    __tablename__ = "specialties"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    blurb: Mapped[str] = mapped_column(String(200), default="")
    # Comma-separated symptom keywords, used by search ("tooth pain" -> Dentist).
    keywords: Mapped[str] = mapped_column(Text, default="")


class Clinic(TimestampMixin, Base):
    __tablename__ = "clinics"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    address: Mapped[str] = mapped_column(String(255))
    locality: Mapped[str] = mapped_column(String(80), index=True)
    city: Mapped[str] = mapped_column(String(80), index=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Doctor(TimestampMixin, Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    # Public handle for the doctor's own booking link: /dr/<slug>
    slug: Mapped[str | None] = mapped_column(String(80), unique=True, index=True)
    specialty_id: Mapped[int] = mapped_column(ForeignKey("specialties.id"), index=True)
    title: Mapped[str] = mapped_column(String(160), default="")  # e.g. "MBBS, MD (Dermatology)"
    registration_no: Mapped[str] = mapped_column(String(60))
    council: Mapped[str] = mapped_column(String(120), default="")
    experience_years: Mapped[int] = mapped_column(Integer, default=0)
    gender: Mapped[str | None] = mapped_column(String(10))
    bio: Mapped[str] = mapped_column(Text, default="")
    languages: Mapped[list[str]] = mapped_column(JSON, default=list)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        _enum(VerificationStatus), default=VerificationStatus.pending, index=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Onboarding and review
    hpr_id: Mapped[str | None] = mapped_column(String(20))
    registration_year: Mapped[int | None] = mapped_column(Integer)
    identity_method: Mapped[str | None] = mapped_column(String(20))  # manual until the registry is connected
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str | None] = mapped_column(
        String(300)
    )  # why the admin rejected, shown to the doctor
    # Verification gate I (profile). See services/verification.py.
    system_of_medicine: Mapped[str | None] = mapped_column(String(20))  # allopathy, dentistry, homoeopathy
    profile_status: Mapped[str | None] = mapped_column(
        String(20)
    )  # draft, in_review, needs_info, verified, rejected, suspended
    profile_note: Mapped[str | None] = mapped_column(String(400))  # message from the admin to the doctor
    registry_result: Mapped[str | None] = mapped_column(
        String(20)
    )  # found, not_found (recorded by the admin)
    registry_note: Mapped[str | None] = mapped_column(String(300))
    registry_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    digilocker_unavailable: Mapped[bool | None] = mapped_column(Boolean)
    decided_by: Mapped[int | None] = mapped_column(
        Integer
    )  # admin who last approved or rejected (appeals go to someone else)
    appeal_note: Mapped[str | None] = mapped_column(String(400))
    appealed_at: Mapped[datetime | None] = mapped_column(DateTime)

    user: Mapped[User] = relationship(back_populates="doctor")
    specialty: Mapped[Specialty] = relationship()
    practices: Mapped[list["Practice"]] = relationship(back_populates="doctor")


class Practice(Base):
    """Where and how a doctor sees patients: a clinic (in person) or video."""

    __tablename__ = "practices"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    clinic_id: Mapped[int | None] = mapped_column(ForeignKey("clinics.id"), index=True)
    mode: Mapped[ConsultMode] = mapped_column(_enum(ConsultMode))
    fee: Mapped[int] = mapped_column(Integer)  # rupees
    slot_minutes: Mapped[int] = mapped_column(Integer, default=15)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    doctor: Mapped[Doctor] = relationship(back_populates="practices")
    clinic: Mapped[Clinic | None] = relationship()
    rules: Mapped[list["ScheduleRule"]] = relationship(
        back_populates="practice", cascade="all, delete-orphan"
    )


class ScheduleRule(Base):
    """Weekly template, e.g. Monday 10:00-13:00."""

    __tablename__ = "schedule_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"), index=True)
    weekday: Mapped[int] = mapped_column(Integer)  # 0 = Monday
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)

    practice: Mapped[Practice] = relationship(back_populates="rules")


class ScheduleBlock(Base):
    """Leave or a one-off block. No slots are offered inside it."""

    __tablename__ = "schedule_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    reason: Mapped[str] = mapped_column(String(120), default="")


class QueueSession(Base):
    """One doctor sitting at one practice on one day: the live queue."""

    __tablename__ = "queue_sessions"
    __table_args__ = (UniqueConstraint("practice_id", "visit_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"))
    visit_date: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Delay broadcast: nobody is seen before this time ("running 30 min late").
    paused_until: Mapped[datetime | None] = mapped_column(DateTime)
    notice: Mapped[str | None] = mapped_column(String(200))
    # Set when the doctor closes the clinic for the day.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Appointment(TimestampMixin, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        # The last line of defence against double booking: one live booking
        # per practice per start time. Walk-ins have no start time (NULL),
        # and NULLs never collide.
        Index(
            "uq_live_slot",
            "practice_id",
            "start_at",
            unique=True,
            postgresql_where=text("status IN ('confirmed','checked_in','in_consult','completed')"),
            sqlite_where=text("status IN ('confirmed','checked_in','in_consult','completed')"),
        ),
        # Walk-in tokens are allocated as MAX+1, which two concurrent walk-ins can read
        # identically (front desk and a patient scanning the QR at the same instant).
        # uq_live_slot cannot catch it because walk-ins have start_at = NULL, so this
        # guards the token itself (task P0-25). Partial, like uq_live_slot: a cancelled
        # booking releases its token for reuse.
        Index(
            "uq_live_token",
            "practice_id",
            "visit_date",
            "token_no",
            unique=True,
            postgresql_where=text("status IN ('confirmed','checked_in','in_consult','completed')"),
            sqlite_where=text("status IN ('confirmed','checked_in','in_consult','completed')"),
        ),
        # Composite indexes for the hot read paths (task P2-18). Every index here used
        # to be single-column while every one of these queries filters on two, so
        # PostgreSQL read one column from an index and then filtered the rest by hand.
        #
        # queue_state(): WHERE practice_id = ? AND visit_date = ?. The clinic TV polls
        # this every 5 seconds per screen, so it is the most-run query in the system.
        Index("ix_appointments_practice_day", "practice_id", "visit_date"),
        # stats_for(): WHERE doctor_id IN (...) AND status = 'completed'. Runs on every
        # doctor search, and reads every completed visit for every matched doctor.
        Index("ix_appointments_doctor_status", "doctor_id", "status"),
        # The reminder sweep: WHERE status = 'confirmed' AND start_at BETWEEN ? AND ?.
        Index("ix_appointments_status_start", "status", "start_at"),
        # A patient's own list: WHERE patient_profile_id = ? ORDER BY visit_date DESC.
        Index("ix_appointments_patient_day", "patient_profile_id", "visit_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    patient_profile_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id"), index=True)
    booked_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[ConsultMode] = mapped_column(_enum(ConsultMode))
    source: Mapped[AppointmentSource] = mapped_column(
        _enum(AppointmentSource), default=AppointmentSource.online
    )
    channel: Mapped[BookingChannel] = mapped_column(_enum(BookingChannel), default=BookingChannel.marketplace)
    commission: Mapped[int] = mapped_column(Integer, default=0)  # rupees the platform keeps
    status: Mapped[AppointmentStatus] = mapped_column(
        _enum(AppointmentStatus), default=AppointmentStatus.confirmed, index=True
    )
    visit_date: Mapped[date] = mapped_column(Date, index=True)
    start_at: Mapped[datetime | None] = mapped_column(DateTime)
    end_at: Mapped[datetime | None] = mapped_column(DateTime)
    token_no: Mapped[int] = mapped_column(Integer)
    fee: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300), default="")
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # How many minutes after the booked slot the consult actually started. Written once
    # when the visit completes, so the on-time percentage is a plain SQL aggregate
    # instead of loading every visit into Python on every search (task P2-04).
    # NULL for walk-ins, which have no slot to be late for.
    minutes_late: Mapped[int | None] = mapped_column(Integer)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    # Arrived / no-show marks can be undone for a few minutes.
    prev_status: Mapped[str | None] = mapped_column(String(20))
    undo_until: Mapped[datetime | None] = mapped_column(DateTime)
    # Visit reminders already sent (in-app today, WhatsApp/SMS later).
    reminded_day_at: Mapped[datetime | None] = mapped_column(DateTime)
    reminded_soon_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Video consults
    video_room_id: Mapped[str | None] = mapped_column(String(64))
    video_consent_at: Mapped[datetime | None] = mapped_column(DateTime)
    patient_joined_at: Mapped[datetime | None] = mapped_column(DateTime)
    doctor_joined_at: Mapped[datetime | None] = mapped_column(DateTime)

    practice: Mapped[Practice] = relationship()
    doctor: Mapped[Doctor] = relationship()
    patient: Mapped[PatientProfile] = relationship()
    prescription: Mapped["Prescription | None"] = relationship(back_populates="appointment", uselist=False)
    review: Mapped["Review | None"] = relationship(back_populates="appointment", uselist=False)


class Prescription(TimestampMixin, Base):
    __tablename__ = "prescriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id"), unique=True)
    diagnosis: Mapped[str] = mapped_column(String(300), default="")
    # [{"name","dosage","frequency","duration","notes"}]
    medicines: Mapped[list[dict]] = mapped_column(JSON, default=list)
    # draft: only the doctor sees it. final: shared with the patient.
    # Editing a shared prescription turns it back into a draft; the patient keeps
    # seeing the last shared version until the doctor shares again.
    status: Mapped[str] = mapped_column(String(10), default="draft")
    version: Mapped[int] = mapped_column(Integer, default=0)  # last shared version, 0 = never shared
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime)
    tests: Mapped[list[str]] = mapped_column(JSON, default=list)
    advice: Mapped[str] = mapped_column(Text, default="")
    follow_up_date: Mapped[date | None] = mapped_column(Date)
    # Recorded at this visit (product review 3.6): see schemas.VitalsIn for the keys.
    # Part of the prescription so they are drafted, shared, versioned and printed with it.
    vitals: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    appointment: Mapped[Appointment] = relationship(back_populates="prescription")


class Review(TimestampMixin, Base):
    """Only completed appointments can be reviewed, once."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id"), unique=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")

    appointment: Mapped[Appointment] = relationship(back_populates="review")


class Notification(TimestampMixin, Base):
    """In-app inbox. The same events go to WhatsApp / SMS once a provider is connected."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # delay | closed | slot_open | checked_in
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(String(400), default="")
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        # inbox(): WHERE user_id = ? ORDER BY id DESC LIMIT 30. Descending so the index
        # is read in the order the query wants rather than sorted afterwards (task P2-18).
        Index("ix_notifications_user_recent", "user_id", id.desc()),
    )


class WaitlistEntry(TimestampMixin, Base):
    """'Tell me if a slot opens on or before this date.'"""

    __tablename__ = "waitlist_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id"))
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"), index=True)
    latest_date: Mapped[date] = mapped_column(Date)
    status: Mapped[WaitlistStatus] = mapped_column(
        _enum(WaitlistStatus), default=WaitlistStatus.active, index=True
    )
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime)

    practice: Mapped[Practice] = relationship()
    profile: Mapped[PatientProfile] = relationship()


class OtpChallenge(Base):
    """A one-time code sent to a mobile number. Only the hash is stored."""

    __tablename__ = "otp_challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    purpose: Mapped[str] = mapped_column(String(20), default="doctor_login")
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)


class WorkplaceKind(str, enum.Enum):
    private_hospital = "private_hospital"
    public_hospital = "public_hospital"
    clinic = "clinic"


class WorkplaceStatus(str, enum.Enum):
    """Gate II (facility) status."""

    in_review = "in_review"
    needs_info = "needs_info"
    verified = "verified"
    rejected = "rejected"


class Workplace(TimestampMixin, Base):
    """A facility the doctor consults at. Gate II checks the facility is real,
    gate III has its reception confirm the doctor works there."""

    __tablename__ = "workplaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    kind: Mapped[WorkplaceKind] = mapped_column(_enum(WorkplaceKind))
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"))
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"))
    state: Mapped[str] = mapped_column(String(60))
    district: Mapped[str] = mapped_column(String(80))
    pincode: Mapped[str] = mapped_column(String(6))
    rohini_id: Mapped[str | None] = mapped_column(String(30))
    ogd_hospital_id: Mapped[int | None] = mapped_column(ForeignKey("ogd_hospitals.id"))
    reception_phone: Mapped[str | None] = mapped_column(String(20))
    reception_email: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[WorkplaceStatus] = mapped_column(_enum(WorkplaceStatus), default=WorkplaceStatus.in_review)
    note: Mapped[str | None] = mapped_column(String(400))  # admin message to the doctor
    # Gate III: reception confirmation by single-use link
    confirm_status: Mapped[str] = mapped_column(
        String(12), default="not_sent"
    )  # not_sent, sent, approved, declined, expired
    confirm_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    confirm_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirm_sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirm_reminded_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirm_sends: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmed_via: Mapped[str | None] = mapped_column(String(10))  # link, phone
    dev_link: Mapped[str | None] = mapped_column(
        String(200)
    )  # test mode only: no SMS is sent, so the link is shown

    clinic: Mapped[Clinic] = relationship()
    practice: Mapped[Practice] = relationship()
    # Added so the reminder sweep can eager-load the doctor with the workplace instead
    # of fetching one per row (task P2-11). Relationship only, so no schema change.
    doctor: Mapped["Doctor"] = relationship()


class DoctorDocument(Base):
    """Uploaded evidence. Stored privately, opened only through short-lived signed links."""

    __tablename__ = "doctor_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    workplace_id: Mapped[int | None] = mapped_column(ForeignKey("workplaces.id"))
    # gov_id, photo, digilocker_cert, state_cert, degree_cert, facility_cert, letterhead
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    size: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(80))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class OgdHospital(Base):
    """Imported OGD National Hospital Directory (government facilities)."""

    __tablename__ = "ogd_hospitals"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    state: Mapped[str] = mapped_column(String(60), index=True)
    district: Mapped[str] = mapped_column(String(80), index=True)
    pincode: Mapped[str | None] = mapped_column(String(6))
    address: Mapped[str] = mapped_column(String(300), default="")
    phone: Mapped[str | None] = mapped_column(String(40))


class PrescriptionVersion(Base):
    """Every shared version of a prescription, frozen. Never edited."""

    __tablename__ = "prescription_versions"
    __table_args__ = (UniqueConstraint("prescription_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    prescription_id: Mapped[int] = mapped_column(ForeignKey("prescriptions.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AuditLog(Base):
    """Append-only. Every read or change of clinical data and every account decision."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[str | None] = mapped_column(String(40), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(45))
    at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


class Consent(Base):
    __tablename__ = "consents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(
        String(20)
    )  # care, notifications, emr_sync, telemedicine, doctor_terms
    version: Mapped[str] = mapped_column(String(20))
    granted_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)


class OutboxEvent(Base):
    """Side effects written in the same transaction as the change; delivered by a background loop."""

    __tablename__ = "outbox_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    aggregate_id: Mapped[str] = mapped_column(String(40))
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id")
    )  # patient account, for the consent check
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    idempotency_key: Mapped[str] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(
        String(10), default="pending", index=True
    )  # pending, sent, skipped, dead
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        # claim_due(): WHERE status = 'pending' AND next_attempt_at <= now
        # ORDER BY id, FOR UPDATE SKIP LOCKED. Runs every 30 seconds per worker, and
        # the table only grows, so scanning it gets slower for ever (task P2-18).
        Index("ix_outbox_pending_due", "status", "next_attempt_at"),
    )


class UserSession(Base):
    """One signed-in session.

    The access token carries this row's id, so a session can be ended server-side
    (task P0-14). A bare JWT cannot be revoked: before this, "log out" only deleted the
    cookie and a stolen token stayed usable for its full 12-hour life.

    Two expiries on purpose:
      * expires_at           slides forward while the session is in use (idle timeout)
      * absolute_expires_at  never moves, so a session cannot live for ever
    """

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    portal: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    # logout | logout_all | password_change | admin | mfa_reset
    revoked_reason: Mapped[str | None] = mapped_column(String(20))
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(200))


class RecoveryCode(Base):
    """Single-use backup code for an administrator who has lost their phone (P0-28).
    Only the hash is stored, exactly like a password."""

    __tablename__ = "recovery_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)


class PlatformSetting(Base):
    """A platform-wide business setting an administrator may change without a deploy.

    Why these are not environment variables: the commission rate is a commercial
    decision that changes in response to the market, and a deploy to change a number is
    a reason not to change it. Everything in `.env` stays what it is -- a fact about the
    deployment (secrets, hostnames, which provider), set once by whoever runs the
    servers.

    Only keys in `app.services.platform_settings.REGISTRY` are accepted, each with its
    own validation, and the registry's default is used when no row exists. So this table
    holds overrides, not state the application needs to start: an empty table is a
    working platform, and `MARKETPLACE_COMMISSION_PCT` in the environment remains the
    value until somebody changes it on the admin screen.

    Every write is mirrored into `audit_log` (append-only), which is what makes the
    commission rate defensible when a doctor disputes an invoice: the rate that applied
    to any appointment is the one in force at its `created_at`.
    """

    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Stored as text whatever the declared type, and parsed by the registry on read.
    # One column keeps the table and its migration trivial; the registry is the schema.
    value: Mapped[str] = mapped_column(String(255))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class EmailCode(Base):
    """A one-time code emailed to prove someone owns an address. Only hashes are stored.

    Nobody reaches the patient or doctor portal with an email address that has not been
    proved this way, so there are two purposes:

    * `signup` -- the account does NOT exist yet. Everything needed to create it waits
      in `payload` (the password already hashed) and becomes an account only when the
      code is entered. Creating the account first and verifying later would let someone
      register your address with their password while you had not verified yet; you
      would then verify an account carrying their password.
    * `login` -- an existing account whose address was never proved; `user_id` says
      which. A correct password then gets a code instead of a session.

    The person holding the code also holds `token` (only its hash is kept here), so a
    code is only ever checked against the sign-up or sign-in it was sent for.
    """

    __tablename__ = "email_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    portal: Mapped[str] = mapped_column(String(10))
    purpose: Mapped[str] = mapped_column(String(10))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    payload: Mapped[dict | None] = mapped_column(JSON)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sends: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_sent_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)


class DeskMember(Base):
    """A receptionist who runs a doctor's front desk (product review 4.1).

    The doctor invites by email; the row holds the invitation until it is accepted, and
    the link between the two afterwards. One receptionist can work several doctors' desks
    (a row each). Revoking keeps the row, for the record, and ends access at once: every
    desk request checks for a live row. Only the invitation token's hash is stored.
    """

    __tablename__ = "desk_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    invited_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
