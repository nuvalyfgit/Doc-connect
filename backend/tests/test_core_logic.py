"""The algorithms that are the product (task P1-10).

The slot engine, the queue ETA model, the commission rules and the three verification
gates are what DocConnect does that its competitors do not. They were the best-written
part of the codebase and the least tested — a combination that holds right up until
someone refactors one of them.

These build their own fixtures instead of leaning on `seed()`, so each case states the
exact situation it is about and a change to the demo data cannot quietly alter what is
being asserted.
"""

import itertools
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal, create_all
from app.models import (
    Appointment,
    AppointmentSource,
    AppointmentStatus,
    BookingChannel,
    Clinic,
    ConsultMode,
    Doctor,
    PatientProfile,
    Practice,
    QueueSession,
    Role,
    ScheduleBlock,
    ScheduleRule,
    Specialty,
    User,
    VerificationStatus,
    Workplace,
    WorkplaceKind,
    WorkplaceStatus,
)
from app.security import hash_password
from app.services import platform_settings
from app.services import verification as v
from app.services.booking import commission_for
from app.services.clock import today_local
from app.services.queue import avg_consult_minutes, queue_state
from app.services.slots import BOOKING_LEAD, Slot, availability, day_slots, first_open
from tests.conftest import QueryCounter

pytestmark = pytest.mark.asyncio

# The next Monday, always strictly in the future.
#
# This was `date(2026, 11, 30)`, chosen because it is a Monday — and it worked until
# 2026-11-30 arrived. The slot engine hides slots whose start has passed
# (`cutoff = now_local() + BOOKING_LEAD` in slots.py), so once that date became today
# and the clock passed 10:00, `test_a_booked_slot_is_not_offered_again` and
# `test_a_cancelled_booking_releases_its_slot` began failing on the calendar rather
# than on anything in the code. A fixed date in a test that asserts availability is a
# time bomb; computing it keeps the booking window ahead of now, forever.
#
# today_local(), not date.today(): the engine reasons in Asia/Kolkata, and near
# midnight UTC the container's own date is the previous day there.
_TODAY = today_local()
MONDAY = _TODAY + timedelta(days=7 - _TODAY.weekday())  # weekday() == 0, never today


def monday_at(hour: int, minute: int = 0) -> datetime:
    """A wall-clock time on MONDAY, the day these tests schedule against."""
    return datetime.combine(MONDAY, time(hour, minute))


# ---------------------------------------------------------------- fixtures


@pytest.fixture
async def db():
    """A completely empty database per test.

    These tests assert on counts and orderings, so a row left behind by a previous
    test changes the answer. The other suites get isolation by calling seed(), which
    drops everything first; this does the same without the demo data.
    """
    from app.db import Base, engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await create_all()
    async with SessionLocal() as session:
        yield session


_seq = itertools.count(1)


async def make_practice(db, *, slot_minutes=15, mode=ConsultMode.in_clinic, fee=500):
    """A doctor with one practice, and nothing else.

    Uses a counter rather than id() for uniqueness: id() can be reused once an object
    is collected, which collided on specialties.slug when a test built several doctors.
    """
    suffix = next(_seq)
    spec = Specialty(name=f"Spec {suffix}", slug=f"spec-{suffix}")
    db.add(spec)
    await db.flush()
    user = User(
        email=f"doc{suffix}@example.com",
        full_name="Dr Test",
        password_hash=hash_password("x" * 20),
        role=Role.doctor,
    )
    db.add(user)
    await db.flush()

    doctor = Doctor(
        user_id=user.id,
        specialty_id=spec.id,
        registration_no=f"REG{suffix}",
        verification_status=VerificationStatus.verified,
        languages=[],
    )
    db.add(doctor)
    await db.flush()

    clinic = Clinic(name="Test Clinic", address="1 Road", locality="Baner", city="Pune")
    db.add(clinic)
    await db.flush()

    practice = Practice(
        doctor_id=doctor.id,
        clinic_id=clinic.id if mode is ConsultMode.in_clinic else None,
        mode=mode,
        fee=fee,
        slot_minutes=slot_minutes,
    )
    db.add(practice)
    await db.flush()
    return doctor, practice


def rule(practice, weekday, start: str, end: str) -> ScheduleRule:
    sh, sm = (int(x) for x in start.split(":"))
    eh, em = (int(x) for x in end.split(":"))
    return ScheduleRule(
        practice_id=practice.id, weekday=weekday, start_time=time(sh, sm), end_time=time(eh, em)
    )


async def add_patient(db, name="Patient") -> PatientProfile:
    p = PatientProfile(name=name, relation="self")
    db.add(p)
    await db.flush()
    return p


async def book(
    db,
    practice,
    doctor,
    profile,
    *,
    start: datetime | None,
    token: int,
    status=AppointmentStatus.confirmed,
    source=AppointmentSource.online,
    visit_date: date | None = None,
    created_at: datetime | None = None,
):
    a = Appointment(
        # Unique per row: `id(object()) % 100` repeats, which collided on
        # appointments.code as soon as two doctors used the same token sequence.
        code=f"DC-{next(_seq):08d}"[:12],
        practice_id=practice.id,
        doctor_id=doctor.id,
        patient_profile_id=profile.id,
        mode=practice.mode,
        source=source,
        channel=BookingChannel.marketplace,
        commission=0,
        status=status,
        visit_date=visit_date or (start.date() if start else MONDAY),
        start_at=start,
        end_at=start + timedelta(minutes=practice.slot_minutes) if start else None,
        token_no=token,
        fee=practice.fee,
        reason="",
        created_at=created_at or datetime(2026, 11, 29, 9, 0),
    )
    db.add(a)
    await db.flush()
    return a


# ---------------------------------------------------------------- slot engine


class TestSlotGeneration:
    async def test_slots_fill_the_session_and_stop_at_the_end(self, db):
        _, practice = await make_practice(db, slot_minutes=15)
        rules = [rule(practice, 0, "10:00", "11:00")]
        slots = day_slots(practice, rules, MONDAY)
        assert len(slots) == 4
        assert slots[0] == (monday_at(10, 0), monday_at(10, 15))
        assert slots[-1][1] == monday_at(11, 0)

    async def test_a_slot_that_would_overrun_the_session_is_not_offered(self, db):
        """10:00-10:50 at 20 minutes gives two slots, not two and a half."""
        _, practice = await make_practice(db, slot_minutes=20)
        slots = day_slots(practice, [rule(practice, 0, "10:00", "10:50")], MONDAY)
        assert len(slots) == 2
        assert slots[-1][1] == monday_at(10, 40)

    async def test_only_rules_for_that_weekday_apply(self, db):
        _, practice = await make_practice(db)
        rules = [rule(practice, 0, "10:00", "11:00"), rule(practice, 2, "15:00", "16:00")]
        assert len(day_slots(practice, rules, MONDAY)) == 4  # Monday only
        assert day_slots(practice, rules, MONDAY + timedelta(days=1)) == []  # Tuesday

    async def test_two_sessions_in_one_day_are_both_offered_in_order(self, db):
        _, practice = await make_practice(db, slot_minutes=30)
        rules = [rule(practice, 0, "17:00", "18:00"), rule(practice, 0, "10:00", "11:00")]
        slots = day_slots(practice, rules, MONDAY)
        assert len(slots) == 4
        assert slots == sorted(slots), "morning session must come before the evening one"


class TestAvailability:
    @pytest.mark.critical
    async def test_a_booked_slot_is_not_offered_again(self, db):
        doctor, practice = await make_practice(db)
        db.add(rule(practice, 0, "10:00", "11:00"))
        profile = await add_patient(db)
        taken = monday_at(10, 15)
        await book(db, practice, doctor, profile, start=taken, token=2)
        await db.commit()

        per_day = (await availability(db, [practice], MONDAY, 1))[practice.id][MONDAY]
        by_start = {s.start: s for s in per_day}
        assert by_start[taken].available is False
        assert by_start[monday_at(10, 0)].available is True

    async def test_a_cancelled_booking_releases_its_slot(self, db):
        doctor, practice = await make_practice(db)
        db.add(rule(practice, 0, "10:00", "11:00"))
        profile = await add_patient(db)
        freed = monday_at(10, 30)
        await book(
            db,
            practice,
            doctor,
            profile,
            start=freed,
            token=3,
            status=AppointmentStatus.cancelled,
        )
        await db.commit()

        per_day = (await availability(db, [practice], MONDAY, 1))[practice.id][MONDAY]
        assert next(s for s in per_day if s.start == freed).available is True

    async def test_leave_removes_the_slots_it_covers_entirely(self, db):
        """A blocked slot is not offered as unavailable — it is not offered at all,
        because the doctor is not there."""
        _, practice = await make_practice(db)
        db.add(rule(practice, 0, "10:00", "12:00"))
        db.add(
            ScheduleBlock(
                practice_id=practice.id,
                start_at=monday_at(10, 30),
                end_at=monday_at(11, 0),
                reason="Ward round",
            )
        )
        await db.commit()

        per_day = (await availability(db, [practice], MONDAY, 1))[practice.id][MONDAY]
        starts = {s.start for s in per_day}
        assert monday_at(10, 30) not in starts
        assert monday_at(10, 45) not in starts
        assert monday_at(10, 15) in starts
        assert monday_at(11, 0) in starts

    @pytest.mark.critical
    async def test_a_closed_day_offers_nothing_bookable(self, db):
        _, practice = await make_practice(db)
        db.add(rule(practice, 0, "10:00", "11:00"))
        db.add(
            QueueSession(
                practice_id=practice.id,
                visit_date=MONDAY,
                closed_at=monday_at(9, 0),
            )
        )
        await db.commit()

        per_day = (await availability(db, [practice], MONDAY, 1))[practice.id][MONDAY]
        assert per_day, "slots still exist in the schedule"
        assert all(s.available is False for s in per_day)

    async def test_slots_too_soon_are_not_bookable(self, db):
        """BOOKING_LEAD exists so a patient cannot book something they cannot reach."""
        from app.services.clock import now_local

        _, practice = await make_practice(db, slot_minutes=15)
        now = now_local()
        today = now.date()
        # A session covering the whole of today, so "now" falls inside it.
        db.add(rule(practice, today.weekday(), "00:00", "23:45"))
        await db.commit()

        per_day = (await availability(db, [practice], today, 1))[practice.id][today]
        cutoff = now + BOOKING_LEAD
        for s in per_day:
            if s.start < cutoff:
                assert s.available is False, f"{s.start} is within the lead time"

    async def test_first_open_finds_the_earliest_day_with_room(self, db):
        tue = MONDAY + timedelta(days=1)
        per_day = {
            MONDAY: [Slot(monday_at(10, 0), monday_at(10, 15), 1, False)],
            tue: [
                Slot(datetime(2026, 12, 1, 10, 0), datetime(2026, 12, 1, 10, 15), 1, True),
                Slot(datetime(2026, 12, 1, 10, 15), datetime(2026, 12, 1, 10, 30), 2, True),
            ],
        }
        day, slots = first_open(per_day)
        assert day == tue
        assert len(slots) == 2

    async def test_first_open_is_honest_when_nothing_is_free(self, db):
        per_day = {MONDAY: [Slot(monday_at(10, 0), monday_at(10, 15), 1, False)]}
        assert first_open(per_day) == (None, [])


# ---------------------------------------------------------------- queue ETA


class TestConsultLength:
    async def test_falls_back_to_the_slot_length_without_enough_history(self, db):
        """Two visits is not a median worth trusting, so the slot length is used."""
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        for i in range(2):
            a = await book(
                db,
                practice,
                doctor,
                profile,
                start=datetime(2026, 11, 23, 10, 0) + timedelta(minutes=i * 15),
                token=i + 1,
                status=AppointmentStatus.completed,
            )
            a.started_at = datetime(2026, 11, 23, 10, 0)
            a.completed_at = datetime(2026, 11, 23, 10, 30)
        await db.commit()
        assert await avg_consult_minutes(db, doctor.id, fallback=15) == 15.0

    async def test_uses_the_doctors_real_median_once_there_is_history(self, db):
        """The headline feature: ETAs come from how long this doctor actually takes,
        not from how long the slot grid says they should."""
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        for i, minutes in enumerate([25, 30, 35, 40]):
            a = await book(
                db,
                practice,
                doctor,
                profile,
                start=datetime(2026, 11, 20 + (i // 3), 10, 0) + timedelta(minutes=(i % 3) * 15),
                token=i + 1,
                status=AppointmentStatus.completed,
            )
            a.started_at = datetime(2026, 11, 23, 10, 0)
            a.completed_at = a.started_at + timedelta(minutes=minutes)
        await db.commit()
        # median(25, 30, 35, 40) = 32.5, not the 15-minute slot length
        assert await avg_consult_minutes(db, doctor.id, fallback=15) == 32.5

    async def test_never_returns_an_implausibly_short_consult(self, db):
        """A run of 30-second visits (a doctor clearing a stuck queue) must not make
        every ETA in the line collapse."""
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        for i in range(5):
            a = await book(
                db,
                practice,
                doctor,
                profile,
                start=datetime(2026, 11, 23, 10, 0) + timedelta(minutes=i * 15),
                token=i + 1,
                status=AppointmentStatus.completed,
            )
            a.started_at = datetime(2026, 11, 23, 10, 0)
            a.completed_at = a.started_at + timedelta(seconds=30)
        await db.commit()
        assert await avg_consult_minutes(db, doctor.id, fallback=15) >= 3.0


class TestQueueOrdering:
    @pytest.mark.critical
    async def test_etas_never_go_backwards_along_the_line(self, db):
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        db.add(rule(practice, MONDAY.weekday(), "10:00", "13:00"))
        for i in range(5):
            await book(
                db,
                practice,
                doctor,
                profile,
                start=monday_at(10, 0) + timedelta(minutes=i * 15),
                token=i + 1,
                visit_date=MONDAY,
            )
        await db.commit()

        state = await queue_state(db, practice, MONDAY)
        etas = [e.eta for e in state.waiting]
        assert etas == sorted(etas), "a patient must never be given an earlier ETA than the one before"

    @pytest.mark.critical
    async def test_nobody_is_promised_a_time_before_their_own_slot(self, db):
        """Running early must not tell a 12:00 patient to arrive at 10:20."""
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        db.add(rule(practice, MONDAY.weekday(), "10:00", "13:00"))
        early = await book(
            db,
            practice,
            doctor,
            profile,
            start=monday_at(10, 0),
            token=1,
            visit_date=MONDAY,
        )
        late = await book(
            db,
            practice,
            doctor,
            profile,
            start=monday_at(12, 0),
            token=9,
            visit_date=MONDAY,
        )
        await db.commit()

        state = await queue_state(db, practice, MONDAY)
        for entry in state.waiting:
            if entry.appointment.id == late.id:
                assert entry.eta >= late.start_at
            if entry.appointment.id == early.id:
                assert entry.eta >= early.start_at

    async def test_walk_ins_take_their_place_by_arrival_time(self, db):
        """A walk-in has no slot, so the line is ordered by when they turned up —
        which is what keeps online bookings and walk-ins in one honest queue."""
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        db.add(rule(practice, MONDAY.weekday(), "10:00", "13:00"))
        await book(
            db,
            practice,
            doctor,
            profile,
            start=monday_at(11, 0),
            token=5,
            visit_date=MONDAY,
        )
        walk_in = await book(
            db,
            practice,
            doctor,
            profile,
            start=None,
            token=101,
            status=AppointmentStatus.checked_in,
            source=AppointmentSource.walk_in,
            visit_date=MONDAY,
            created_at=monday_at(10, 5),
        )
        await db.commit()

        state = await queue_state(db, practice, MONDAY)
        order = [e.appointment.id for e in state.waiting]
        assert walk_in.id in order
        assert order.index(walk_in.id) == 0, "arrived at 10:05, so ahead of the 11:00 booking"

    @pytest.mark.critical
    async def test_a_delay_broadcast_pushes_every_eta_back(self, db):
        """One tap on "running late" has to move the whole line, not just the next
        patient — that is the feature."""
        from app.services.clock import now_local

        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        today = now_local().date()
        db.add(rule(practice, today.weekday(), "00:00", "23:45"))
        base = datetime.combine(today, time(0, 0))
        for i in range(3):
            await book(
                db,
                practice,
                doctor,
                profile,
                start=base + timedelta(minutes=i * 15),
                token=i + 1,
                visit_date=today,
            )
        await db.commit()
        before = [e.eta for e in (await queue_state(db, practice, today)).waiting]

        paused_until = now_local() + timedelta(minutes=45)
        db.add(
            QueueSession(
                practice_id=practice.id,
                visit_date=today,
                started_at=now_local() - timedelta(hours=1),
                paused_until=paused_until,
                notice="Running about 45 min late",
            )
        )
        await db.commit()

        state = await queue_state(db, practice, today)
        after = [e.eta for e in state.waiting]
        assert state.notice_active is True
        assert state.delay_minutes >= 44
        assert all(eta >= paused_until for eta in after), "nobody is seen before the doctor is back"
        assert after[0] > before[0]

    async def test_the_patient_in_the_room_is_reported_separately(self, db):
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        db.add(rule(practice, MONDAY.weekday(), "10:00", "13:00"))
        serving = await book(
            db,
            practice,
            doctor,
            profile,
            start=monday_at(10, 0),
            token=1,
            status=AppointmentStatus.in_consult,
            visit_date=MONDAY,
        )
        serving.started_at = monday_at(10, 2)
        await book(
            db,
            practice,
            doctor,
            profile,
            start=monday_at(10, 15),
            token=2,
            visit_date=MONDAY,
        )
        await db.commit()

        state = await queue_state(db, practice, MONDAY)
        assert state.now_serving is not None
        assert state.now_serving.id == serving.id
        assert serving.id not in [e.appointment.id for e in state.waiting]
        # With someone in the room, the next patient has one person ahead of them.
        assert state.waiting[0].position == 1

    async def test_completed_and_cancelled_patients_leave_the_line(self, db):
        doctor, practice = await make_practice(db, slot_minutes=15)
        profile = await add_patient(db)
        db.add(rule(practice, MONDAY.weekday(), "10:00", "13:00"))
        for i, status in enumerate(
            [
                AppointmentStatus.completed,
                AppointmentStatus.cancelled,
                AppointmentStatus.no_show,
                AppointmentStatus.confirmed,
            ]
        ):
            a = await book(
                db,
                practice,
                doctor,
                profile,
                start=monday_at(10, 0) + timedelta(minutes=i * 15),
                token=i + 1,
                status=status,
                visit_date=MONDAY,
            )
            if status is AppointmentStatus.completed:
                a.completed_at = monday_at(10, 20)
        await db.commit()

        state = await queue_state(db, practice, MONDAY)
        assert len(state.waiting) == 1
        assert len(state.done) == 1


# ---------------------------------------------------------------- commission


class TestCommission:
    @pytest.mark.critical
    async def test_marketplace_bookings_carry_the_platform_cut(self, db):
        from app.config import get_settings

        pct = get_settings().marketplace_commission_pct
        assert await commission_for(db, 1000, BookingChannel.marketplace) == round(1000 * pct / 100)

    @pytest.mark.critical
    async def test_the_doctors_own_link_is_free(self, db):
        """The promise behind /dr/<slug>: a patient the doctor brought is theirs."""
        assert await commission_for(db, 1000, BookingChannel.doctor_link) == 0

    async def test_walk_ins_and_qr_check_ins_are_free(self, db):
        assert await commission_for(db, 1000, BookingChannel.clinic) == 0

    async def test_a_free_consult_owes_nothing(self, db):
        assert await commission_for(db, 0, BookingChannel.marketplace) == 0

    async def test_the_cut_is_rounded_to_whole_rupees(self, db):
        """Fees are integers in rupees, so the commission must be too — a fractional
        paisa would not reconcile against a payout."""
        for fee in (333, 777, 1, 99):
            assert isinstance(await commission_for(db, fee, BookingChannel.marketplace), int)

    @pytest.mark.critical
    async def test_the_admin_rate_overrides_the_environment_default(self, db):
        """The point of making the rate a platform setting: an administrator changes it
        and the next booking uses the new number, with no deploy and no restart."""
        await platform_settings.set_int(db, "marketplace_commission_pct", 25, actor_user_id=None)
        await db.commit()
        assert await commission_for(db, 1000, BookingChannel.marketplace) == 250

    async def test_zero_commission_is_a_real_setting_not_an_unset_one(self, db):
        """0% must be distinguishable from "never configured". If a stored zero fell
        back to the registry default, an administrator could not run a free platform."""
        await platform_settings.set_int(db, "marketplace_commission_pct", 0, actor_user_id=None)
        await db.commit()
        assert await commission_for(db, 1000, BookingChannel.marketplace) == 0

    async def test_free_channels_never_read_the_setting(self, db):
        """A walk-in should not pay for a database round trip to be told it owes zero."""
        await platform_settings.set_int(db, "marketplace_commission_pct", 30, actor_user_id=None)
        await db.commit()
        with QueryCounter() as qc:
            assert await commission_for(db, 1000, BookingChannel.clinic) == 0
        assert qc.count == 0, f"expected no queries, ran: {qc.statements}"


# ---------------------------------------------------------------- verification gates


class TestVerificationGates:
    async def _doctor_with_facility(self, db, *, profile_status, wp_status, confirm_status):
        doctor, practice = await make_practice(db)
        doctor.profile_status = profile_status
        clinic = await db.scalar(select(Clinic).where(Clinic.id == practice.clinic_id))
        wp = Workplace(
            doctor_id=doctor.id,
            kind=WorkplaceKind.clinic,
            clinic_id=clinic.id,
            practice_id=practice.id,
            state="Maharashtra",
            district="Pune",
            pincode="411045",
            status=wp_status,
            confirm_status=confirm_status,
        )
        db.add(wp)
        await db.flush()
        return doctor, practice, wp

    async def test_a_facility_needs_both_gate_two_and_gate_three(self, db):
        _, _, verified_and_confirmed = await self._doctor_with_facility(
            db,
            profile_status="verified",
            wp_status=WorkplaceStatus.verified,
            confirm_status="approved",
        )
        assert v.facility_ok(verified_and_confirmed) is True

        for wp_status, confirm in [
            (WorkplaceStatus.in_review, "approved"),  # gate II not done
            (WorkplaceStatus.verified, "sent"),  # gate III not answered
            (WorkplaceStatus.verified, "declined"),  # reception said no
            (WorkplaceStatus.rejected, "approved"),  # facility rejected
        ]:
            _, _, wp = await self._doctor_with_facility(
                db,
                profile_status="verified",
                wp_status=wp_status,
                confirm_status=confirm,
            )
            assert v.facility_ok(wp) is False, f"{wp_status}/{confirm} must not pass"

    @pytest.mark.critical
    async def test_the_badge_needs_gate_one_and_a_passing_facility(self, db):
        doctor, practice, _ = await self._doctor_with_facility(
            db,
            profile_status="verified",
            wp_status=WorkplaceStatus.verified,
            confirm_status="approved",
        )
        await v.refresh_badge(db, doctor)
        await db.commit()
        assert doctor.verification_status is VerificationStatus.verified
        assert practice.is_active is True, "a verified doctor's practice must be bookable"

    @pytest.mark.critical
    async def test_gate_one_alone_does_not_make_a_doctor_visible(self, db):
        """Profile verified but no facility confirmed: the doctor must stay hidden and
        unbookable. This is the invariant the whole three-gate design exists for."""
        doctor, practice, _ = await self._doctor_with_facility(
            db,
            profile_status="verified",
            wp_status=WorkplaceStatus.in_review,
            confirm_status="not_sent",
        )
        await v.refresh_badge(db, doctor)
        await db.commit()
        assert doctor.verification_status is VerificationStatus.pending
        assert practice.is_active is False

    @pytest.mark.critical
    async def test_suspending_a_doctor_takes_their_practice_offline(self, db):
        doctor, practice, _ = await self._doctor_with_facility(
            db,
            profile_status="verified",
            wp_status=WorkplaceStatus.verified,
            confirm_status="approved",
        )
        await v.refresh_badge(db, doctor)
        await db.commit()
        assert practice.is_active is True

        doctor.profile_status = "suspended"
        await v.refresh_badge(db, doctor)
        await db.commit()
        assert doctor.verification_status is VerificationStatus.suspended
        assert practice.is_active is False, "a suspended doctor must stop taking bookings"

    async def test_a_rejected_doctor_is_marked_rejected(self, db):
        doctor, practice, _ = await self._doctor_with_facility(
            db,
            profile_status="rejected",
            wp_status=WorkplaceStatus.verified,
            confirm_status="approved",
        )
        await v.refresh_badge(db, doctor)
        await db.commit()
        assert doctor.verification_status is VerificationStatus.rejected
        assert practice.is_active is False

    async def test_a_doctor_still_filling_the_form_is_onboarding(self, db):
        doctor, _, _ = await self._doctor_with_facility(
            db,
            profile_status="draft",
            wp_status=WorkplaceStatus.in_review,
            confirm_status="not_sent",
        )
        await v.refresh_badge(db, doctor)
        await db.commit()
        assert doctor.verification_status is VerificationStatus.onboarding


# ---------------------------------------------------------------- outbox retry


class TestOutboxRetry:
    @pytest.mark.critical
    async def test_a_failing_delivery_backs_off_then_gives_up(self, db, monkeypatch):
        """The receiver being down for hours must not lose the event, and must not
        retry for ever either."""
        from app.services import outbox
        from app.services.outbox import BACKOFF, deliver_due, emit

        async def always_fails(_db, _event):
            raise RuntimeError("EMR answered 503")

        monkeypatch.setattr(outbox, "_deliver_emr", always_fails)

        await emit(db, "appointment.booked", 1, {"appointment_id": 1})
        await db.commit()

        from app.models import OutboxEvent

        for attempt in range(1, len(BACKOFF) + 1):
            assert await deliver_due(db) == 1
            event = await db.scalar(select(OutboxEvent))
            assert event.attempts == attempt
            if attempt <= len(BACKOFF):
                assert event.status == "pending", "a transient failure must stay retryable"
                assert event.last_error
                # Pushed into the future, so the next pass does not pick it up at once.
                event.next_attempt_at = event.created_at  # make it due again

        await db.commit()
        assert await deliver_due(db) == 1
        event = await db.scalar(select(OutboxEvent))
        assert event.status == "dead", "it must stop retrying eventually"
        assert event.attempts == len(BACKOFF) + 1

    async def test_a_dead_event_can_be_replayed(self, db, monkeypatch):
        """Task P1-16: the receiver coming back must not require editing rows by hand."""
        from app.models import OutboxEvent
        from app.services import outbox
        from app.services.outbox import emit, replay_dead

        await emit(db, "appointment.completed", 7, {"appointment_id": 7})
        await db.commit()
        event = await db.scalar(select(OutboxEvent))
        event.status = "dead"
        event.attempts = 9
        event.last_error = "EMR answered 503"
        await db.commit()

        assert await replay_dead(db) == 1
        event = await db.scalar(select(OutboxEvent))
        assert event.status == "pending"
        assert event.attempts == 0, "the full backoff schedule should be available again"
        assert event.last_error is None

        # And it delivers once the receiver is healthy.
        async def succeeds(_db, _event):
            return "sent", None

        monkeypatch.setattr(outbox, "_deliver_emr", succeeds)
        await outbox.deliver_due(db)
        event = await db.scalar(select(OutboxEvent))
        assert event.status == "sent"
        assert event.sent_at is not None

    async def test_an_event_not_yet_due_is_left_alone(self, db):
        from app.models import OutboxEvent
        from app.services.clock import now_local
        from app.services.outbox import deliver_due, emit

        await emit(db, "appointment.booked", 2, {"appointment_id": 2})
        await db.commit()
        event = await db.scalar(select(OutboxEvent))
        event.next_attempt_at = now_local() + timedelta(hours=1)
        await db.commit()

        assert await deliver_due(db) == 0, "a backed-off event must not be retried early"

    @pytest.mark.critical
    async def test_each_event_is_settled_before_the_next_is_delivered(self, db, monkeypatch):
        """P1-35. A batch used to be claimed and committed as one transaction around up
        to 50 POSTs. PostgreSQL kills a transaction left idle for 60s, so a slow receiver
        lost every attempts/backoff/status write in the batch and the same events were
        re-sent every tick, for ever.

        Observed from a second connection, which only sees committed rows: by the time
        the third event is being delivered, the first two must already be settled."""
        from app.db import SessionLocal
        from app.models import OutboxEvent
        from app.services import outbox
        from app.services.outbox import deliver_due, emit

        settled_when_delivering: list[int] = []

        async def records_what_is_committed(_db, _event):
            async with SessionLocal() as other:
                settled_when_delivering.append(
                    await other.scalar(
                        select(func.count(OutboxEvent.id)).where(OutboxEvent.status != "pending")
                    )
                )
            return "sent", None

        monkeypatch.setattr(outbox, "_deliver_emr", records_what_is_committed)
        for i in range(3):
            await emit(db, "appointment.booked", i, {"appointment_id": i})
        await db.commit()

        assert await deliver_due(db) == 3
        assert settled_when_delivering == [0, 1, 2], (
            "events must be committed one at a time, not held in one batch transaction: "
            f"saw {settled_when_delivering}"
        )

    async def test_a_hanging_receiver_is_cut_off_and_backed_off(self, db, monkeypatch):
        """P1-35. httpx's timeout is per phase, so it does not bound a request; the hard
        ceiling does. The attempt must be recorded and backed off, with a readable
        error rather than the empty str() of a TimeoutError."""
        import asyncio

        from app.models import OutboxEvent
        from app.services import outbox
        from app.services.outbox import deliver_due, emit

        class HangingClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

            async def post(self, *_a, **_kw):
                await asyncio.sleep(5)

        monkeypatch.setattr(outbox.settings, "emr_webhook_url", "https://emr.example/hook")
        monkeypatch.setattr(outbox.settings, "emr_webhook_secret", "s" * 32)
        monkeypatch.setattr(outbox.httpx, "AsyncClient", lambda **_kw: HangingClient())
        monkeypatch.setattr(outbox, "DELIVERY_TIMEOUT_SECONDS", 0.05)

        await emit(db, "appointment.completed", 9, {"appointment_id": 9})
        await db.commit()
        assert await deliver_due(db) == 1

        event = await db.scalar(select(OutboxEvent))
        assert event.attempts == 1
        assert event.status == "pending", "a timeout is transient and must be retried"
        assert event.last_error == "TimeoutError"
        assert event.next_attempt_at > event.created_at, "it must be backed off, not retried at once"


# ---------------------------------------------------------------- EMR contract


class TestEmrDeliveryContract:
    """Task P1-15. The receiver dedupes on Idempotency-Key, which is the only reason a
    replay (task P1-16) or a double-claim is safe. These assert our half of that
    contract: the key exists, it is stable across retries, and it is unique per event."""

    async def test_every_event_gets_a_unique_idempotency_key(self, db):
        from app.models import OutboxEvent
        from app.services.outbox import emit

        for i in range(5):
            await emit(db, "appointment.booked", i, {"appointment_id": i})
        await db.commit()

        keys = list(await db.scalars(select(OutboxEvent.idempotency_key)))
        assert len(keys) == 5
        assert all(keys), "an event with no idempotency key cannot be deduped"
        assert len(set(keys)) == 5, "keys must be unique per event"

    async def test_the_key_does_not_change_between_retries(self, db, monkeypatch):
        """If it changed on retry, the receiver would treat each attempt as a new
        clinical event — which is exactly the duplicate this guards against."""
        from app.models import OutboxEvent
        from app.services import outbox
        from app.services.outbox import deliver_due, emit

        async def always_fails(_db, _event):
            raise RuntimeError("EMR answered 503")

        monkeypatch.setattr(outbox, "_deliver_emr", always_fails)

        await emit(db, "appointment.completed", 1, {"appointment_id": 1})
        await db.commit()
        first = await db.scalar(select(OutboxEvent.idempotency_key))

        for _ in range(3):
            await deliver_due(db)
            event = await db.scalar(select(OutboxEvent))
            event.next_attempt_at = event.created_at  # make it due again
            await db.commit()

        assert await db.scalar(select(OutboxEvent.idempotency_key)) == first

    async def test_the_signed_body_carries_the_key_and_the_event_type(self, db, monkeypatch):
        """The receiver verifies an HMAC over the body, so the key has to be inside the
        signed payload as well as in the header — a header alone could be rewritten in
        transit without breaking the signature."""
        import json

        from app.services import outbox
        from app.services.outbox import deliver_due, emit

        captured: dict = {}

        class FakeResponse:
            status_code = 200

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

            async def post(self, url, content=None, headers=None):
                captured["url"] = url
                captured["body"] = json.loads(content)
                captured["headers"] = headers
                return FakeResponse()

        monkeypatch.setattr(outbox.settings, "emr_webhook_url", "https://emr.example/hook")
        monkeypatch.setattr(outbox.settings, "emr_webhook_secret", "s" * 32)
        monkeypatch.setattr(outbox.httpx, "AsyncClient", lambda **_kw: FakeClient())

        await emit(db, "prescription.shared", 42, {"appointment_id": 42, "version": 1})
        await db.commit()
        assert await deliver_due(db) == 1

        assert captured["body"]["event"] == "prescription.shared"
        assert captured["body"]["id"], "the idempotency key must be in the signed body"
        assert captured["headers"]["Idempotency-Key"] == captured["body"]["id"]
        assert captured["headers"]["X-DocConnect-Signature"].startswith("sha256=")


# ---------------------------------------------------------------- doctor stats (P2-04)


class TestDoctorStats:
    """`stats_for` is aggregated by the database now (task P2-04). It used to load one
    row per completed appointment for every doctor in a search result and reduce them
    in Python, which made every search slower the more visits a doctor had.

    These compare the SQL result against the obvious Python reduction, so the two
    cannot drift apart later.
    """

    async def _completed(self, db, doctor, practice, profile, lateness: list[int]):
        from app.services.booking import record_lateness

        for i, late in enumerate(lateness):
            a = await book(
                db,
                practice,
                doctor,
                profile,
                start=datetime(2026, 11, 20, 10, 0) + timedelta(minutes=i * 20),
                token=i + 1,
                status=AppointmentStatus.completed,
                visit_date=date(2026, 11, 20),
            )
            a.started_at = a.start_at + timedelta(minutes=late)
            a.completed_at = a.started_at + timedelta(minutes=10)
            record_lateness(a)
        await db.commit()

    async def test_patients_seen_counts_completed_visits(self, db):
        from app.services.doctor_stats import stats_for

        doctor, practice = await make_practice(db)
        profile = await add_patient(db)
        await self._completed(db, doctor, practice, profile, [2, 5, 30, 1])
        # A cancelled visit is not a patient seen.
        await book(
            db,
            practice,
            doctor,
            profile,
            start=datetime(2026, 11, 20, 15, 0),
            token=99,
            status=AppointmentStatus.cancelled,
            visit_date=date(2026, 11, 20),
        )
        await db.commit()

        stats = (await stats_for(db, [doctor.id]))[doctor.id]
        assert stats.patients_seen == 4

    async def test_on_time_matches_a_python_reduction(self, db):
        from app.services.doctor_stats import ON_TIME_GRACE_MIN, stats_for

        doctor, practice = await make_practice(db)
        profile = await add_patient(db)
        lateness = [0, 5, 14, 15, 16, 40, 2]
        await self._completed(db, doctor, practice, profile, lateness)

        expected = round(100 * sum(1 for m in lateness if m <= ON_TIME_GRACE_MIN) / len(lateness))
        stats = (await stats_for(db, [doctor.id]))[doctor.id]
        assert stats.on_time_pct == expected, f"SQL said {stats.on_time_pct}, Python says {expected}"

    async def test_exactly_on_the_grace_boundary_counts_as_on_time(self, db):
        from app.services.doctor_stats import stats_for

        doctor, practice = await make_practice(db)
        profile = await add_patient(db)
        await self._completed(db, doctor, practice, profile, [15, 15, 15])
        assert (await stats_for(db, [doctor.id]))[doctor.id].on_time_pct == 100

    async def test_too_few_timed_visits_shows_no_percentage(self, db):
        """Two visits is luck, not punctuality, so no number is better than a
        misleading one."""
        from app.services.doctor_stats import stats_for

        doctor, practice = await make_practice(db)
        profile = await add_patient(db)
        await self._completed(db, doctor, practice, profile, [0, 40])
        stats = (await stats_for(db, [doctor.id]))[doctor.id]
        assert stats.on_time_pct is None
        assert stats.patients_seen == 2, "the visits still count, only the percentage is withheld"

    async def test_walk_ins_do_not_flatter_punctuality(self, db):
        """A walk-in has no slot to be late for. Counting them as on time would let a
        doctor who only takes walk-ins show 100%."""
        from app.services.booking import record_lateness
        from app.services.doctor_stats import stats_for

        doctor, practice = await make_practice(db)
        profile = await add_patient(db)
        await self._completed(db, doctor, practice, profile, [40, 45, 50])  # all late

        for i in range(5):
            a = await book(
                db,
                practice,
                doctor,
                profile,
                start=None,
                token=101 + i,
                status=AppointmentStatus.completed,
                source=AppointmentSource.walk_in,
                visit_date=date(2026, 11, 20),
            )
            a.started_at = datetime(2026, 11, 20, 16, 0)
            a.completed_at = datetime(2026, 11, 20, 16, 10)
            record_lateness(a)
            assert a.minutes_late is None, "a walk-in has no lateness to record"
        await db.commit()

        stats = (await stats_for(db, [doctor.id]))[doctor.id]
        assert stats.patients_seen == 8, "walk-ins are still patients seen"
        assert stats.on_time_pct == 0, "but they must not count toward punctuality"

    async def test_several_doctors_are_scored_independently(self, db):
        from app.services.doctor_stats import stats_for

        punctual, p1 = await make_practice(db)
        late, p2 = await make_practice(db)
        profile = await add_patient(db)
        await self._completed(db, punctual, p1, profile, [1, 2, 3, 4])
        await self._completed(db, late, p2, profile, [40, 50, 60, 70])

        stats = await stats_for(db, [punctual.id, late.id])
        assert stats[punctual.id].on_time_pct == 100
        assert stats[late.id].on_time_pct == 0

    async def test_a_doctor_with_no_visits_gets_empty_stats(self, db):
        from app.services.doctor_stats import stats_for

        doctor, _ = await make_practice(db)
        stats = (await stats_for(db, [doctor.id]))[doctor.id]
        assert stats.patients_seen == 0
        assert stats.on_time_pct is None
        assert stats.rating is None
        assert stats.review_count == 0

    async def test_it_does_not_read_a_row_per_visit(self, db):
        """The regression this guards: it used to be one row per completed visit, so a
        popular doctor made every search that matched them slower."""
        from sqlalchemy import event

        from app.db import engine
        from app.services.doctor_stats import stats_for

        doctor, practice = await make_practice(db)
        profile = await add_patient(db)
        await self._completed(db, doctor, practice, profile, [i % 30 for i in range(40)])

        seen: list[str] = []

        def record(_c, _cur, statement, *_rest):
            seen.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            await stats_for(db, [doctor.id])
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)

        # One query for reviews, one for the visit aggregate. Never per-visit.
        assert len(seen) <= 3, f"expected a couple of aggregates, issued {len(seen)}"
        assert all("GROUP BY" in q.upper() for q in seen), "every query should aggregate"


# ---------------------------------------------------------------- queue cache (P2-15)


class TestQueueCaching:
    """The clinic TV polls the public queue every 5 seconds per screen, so the response
    is cached and the key dropped whenever the queue changes (task P2-15).

    The test suite runs without Redis, so caching itself is a no-op here — which is the
    point of these: the endpoint must stay correct and conditional requests must still
    work when there is no cache at all.
    """

    async def test_the_endpoint_works_without_a_cache(self, db):
        import httpx

        from app.main import app
        from app.seed import seed

        await seed()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            r = await c.get("/api/clinic-queue/1")
            assert r.status_code == 200, r.text
            assert r.headers.get("etag"), "an ETag is needed for conditional requests"
            assert r.headers.get("x-cache") == "miss", "no Redis means never a hit"

    async def test_a_conditional_request_gets_304_with_no_body(self, db):
        """Saves sending the whole queue to every screen every few seconds, which on a
        clinic's connection is the part they notice."""
        import httpx

        from app.main import app
        from app.seed import seed

        await seed()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            first = await c.get("/api/clinic-queue/1")
            etag = first.headers["etag"]

            again = await c.get("/api/clinic-queue/1", headers={"If-None-Match": etag})
            assert again.status_code == 304
            assert not again.content, "a 304 must not carry a body"
            assert again.headers["etag"] == etag

    async def test_a_stale_etag_gets_the_full_response(self, db):
        import httpx

        from app.main import app
        from app.seed import seed

        await seed()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            r = await c.get("/api/clinic-queue/1", headers={"If-None-Match": 'W/"notthisone"'})
            assert r.status_code == 200
            assert r.json()["practice"]

    async def test_the_etag_changes_when_the_queue_changes(self, db):
        """If it did not, a TV holding the old ETag would keep getting 304 and never
        show the patient who just arrived."""
        import httpx

        from app.main import app
        from app.seed import DEMO_PASSWORD, seed

        await seed()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            before = (await c.get("/api/clinic-queue/1")).headers["etag"]

            await c.post(
                "/api/auth/doctor/login",
                json={"email": "doctor@docconnect.dev", "password": DEMO_PASSWORD},
            )
            pid = (await c.get("/api/doctor/queue")).json()["practice"]["id"]
            r = await c.post(
                "/api/doctor/walk-ins",
                json={"practice_id": pid, "name": "Cache Probe", "phone": "9000099001"},
            )
            assert r.status_code == 201, r.text

            after = (await c.get(f"/api/clinic-queue/{pid}")).headers["etag"]
            assert after != before, "the ETag must move when the line does"

    async def test_cache_helpers_degrade_quietly_without_redis(self, db):
        """A cache that is down must behave exactly like a cache miss, never an error."""
        from datetime import date as _date

        from app.services import cache

        key = cache.queue_key(999, _date(2026, 1, 1))
        assert await cache.get_json(key) is None
        await cache.set_json(key, {"anything": True})  # must not raise
        await cache.invalidate_queue(999, _date(2026, 1, 1))  # must not raise
        assert await cache.get_json(key) is None

    async def test_the_etag_is_stable_for_identical_state(self, db):
        from app.services import cache

        payload = {"now_serving": 3, "waiting": 2, "next": [{"token": 4}]}
        assert cache.etag_for(payload) == cache.etag_for(dict(reversed(list(payload.items()))))
        assert cache.etag_for(payload) != cache.etag_for({**payload, "now_serving": 4})
