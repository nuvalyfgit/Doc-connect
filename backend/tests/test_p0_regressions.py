"""Regression tests for the P0 correctness fixes (task P0-22).

One test per bug, each written so it fails against the old behaviour:
  P0-19  booking committed before the outbox event was written
  P0-20  every walk-in created a brand-new patient profile
  P0-25  walk-in tokens could be issued twice (no unique index)
  P0-11  prescriptions could read as 'final' without ever having been shared
"""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models import (
    Appointment,
    AppointmentSource,
    AppointmentStatus,
    BookingChannel,
    Notification,
    OutboxEvent,
    PatientProfile,
    Prescription,
)
from app.seed import DEMO_PASSWORD, seed

pytestmark = pytest.mark.asyncio

HOUSEHOLD_PHONE = "9876500011"


@pytest.fixture
async def client():
    import httpx

    from app.main import app

    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def login(c, portal, email):
    r = await c.post(f"/api/auth/{portal}/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- P0-19


@pytest.mark.critical
async def test_booking_writes_its_outbox_event_and_notification(client):
    """The event and the doctor's notification must be saved with the booking.

    They used to be written in a second transaction after the commit, so a crash in
    between left a confirmed booking that the EMR never heard about and that the doctor
    was never told about.
    """
    results = (await client.get("/api/doctors", params={"q": "skin"})).json()["results"]
    practice = next(p for d in results for p in d["practices"] if p["next_slots"])
    slot = practice["next_slots"][0]

    await login(client, "patient", "patient@docconnect.dev")
    profiles = (await client.get("/api/patient/profiles")).json()
    child = next(p for p in profiles if p["relation"] == "child")

    r = await client.post(
        "/api/patient/appointments",
        json={"practice_id": practice["id"], "start_at": slot, "profile_id": child["id"]},
    )
    assert r.status_code == 201, r.text
    appt_id = r.json()["id"]

    async with SessionLocal() as db:
        event = await db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "appointment.booked",
                OutboxEvent.aggregate_id == str(appt_id),
            )
        )
        assert event is not None, "no outbox event was written for the booking"
        assert event.status == "pending"
        assert event.payload["code"] == r.json()["code"]

        told = await db.scalar(select(func.count(Notification.id)).where(Notification.kind == "booking"))
        assert told >= 1, "the doctor was not notified of the booking"


@pytest.mark.critical
async def test_no_live_booking_exists_without_its_event(client):
    """The outbox invariant, stated directly: every appointment booked through the API
    has an event. Walk-ins and seeded rows are excluded — they are not booked this way."""
    results = (await client.get("/api/doctors", params={"q": "tooth"})).json()["results"]
    practice = next(p for d in results for p in d["practices"] if p["next_slots"])

    await login(client, "patient", "patient@docconnect.dev")
    profiles = (await client.get("/api/patient/profiles")).json()
    booked = []
    for prof in profiles[:2]:
        slots = practice["next_slots"]
        for slot in slots:
            r = await client.post(
                "/api/patient/appointments",
                json={"practice_id": practice["id"], "start_at": slot, "profile_id": prof["id"]},
            )
            if r.status_code == 201:
                booked.append(r.json()["id"])
                break
    assert booked, "could not book anything, so the invariant was never exercised"

    async with SessionLocal() as db:
        events = set(
            (
                await db.scalars(
                    select(OutboxEvent.aggregate_id).where(OutboxEvent.event_type == "appointment.booked")
                )
            ).all()
        )
    missing = [i for i in booked if str(i) not in events]
    assert not missing, f"appointments saved with no outbox event: {missing}"


# ---------------------------------------------------------------- P0-20


@pytest.mark.critical
async def test_returning_walk_in_reuses_their_profile(client):
    """A monthly walk-in used to become a new "patient" on every visit, inflating
    visit counts, admin patient lists and the doctor's CSV export."""
    await login(client, "doctor", "doctor@docconnect.dev")
    pid = (await client.get("/api/doctor/queue")).json()["practice"]["id"]

    for _ in range(3):
        r = await client.post(
            "/api/doctor/walk-ins",
            json={"practice_id": pid, "name": "Ramesh Kumar", "phone": HOUSEHOLD_PHONE},
        )
        assert r.status_code == 201, r.text

    async with SessionLocal() as db:
        n = await db.scalar(
            select(func.count(PatientProfile.id)).where(
                PatientProfile.phone == HOUSEHOLD_PHONE,
                func.lower(PatientProfile.name) == "ramesh kumar",
            )
        )
    assert n == 1, f"three visits by one walk-in created {n} profiles"


@pytest.mark.critical
async def test_household_sharing_a_phone_stays_separate_people(client):
    """One phone number per family is normal here, so matching on phone alone would
    merge a mother and her child into a single patient record."""
    await login(client, "doctor", "doctor@docconnect.dev")
    pid = (await client.get("/api/doctor/queue")).json()["practice"]["id"]

    for name in ("Ramesh Kumar", "Sita Kumar"):
        r = await client.post(
            "/api/doctor/walk-ins",
            json={"practice_id": pid, "name": name, "phone": HOUSEHOLD_PHONE},
        )
        assert r.status_code == 201, r.text

    async with SessionLocal() as db:
        n = await db.scalar(
            select(func.count(PatientProfile.id)).where(PatientProfile.phone == HOUSEHOLD_PHONE)
        )
    assert n == 2, f"two different people on one phone collapsed into {n} profile(s)"


# ---------------------------------------------------------------- P0-25


@pytest.mark.critical
async def test_duplicate_live_token_is_rejected_by_the_database(client):
    """uq_live_token is the real guarantee. Retries and the advisory lock reduce
    collisions; this index is what makes a double-issued token impossible."""
    async with SessionLocal() as db:
        live = await db.scalar(
            select(Appointment).where(Appointment.status == AppointmentStatus.confirmed).limit(1)
        )
        assert live is not None

        db.add(
            Appointment(
                code="DC-DUPTOK",
                practice_id=live.practice_id,
                doctor_id=live.doctor_id,
                patient_profile_id=live.patient_profile_id,
                mode=live.mode,
                source=AppointmentSource.walk_in,
                channel=BookingChannel.clinic,
                commission=0,
                status=AppointmentStatus.checked_in,
                visit_date=live.visit_date,
                token_no=live.token_no,
                fee=0,
                reason="duplicate token",
            )
        )
        with pytest.raises(IntegrityError):
            await db.flush()


@pytest.mark.critical
async def test_a_cancelled_booking_releases_its_token(client):
    """The index is partial on purpose: once a booking is cancelled its token is free
    again, exactly as uq_live_slot frees the slot."""
    async with SessionLocal() as db:
        live = await db.scalar(
            select(Appointment).where(Appointment.status == AppointmentStatus.confirmed).limit(1)
        )
        live.status = AppointmentStatus.cancelled
        await db.flush()

        db.add(
            Appointment(
                code="DC-REUSED",
                practice_id=live.practice_id,
                doctor_id=live.doctor_id,
                patient_profile_id=live.patient_profile_id,
                mode=live.mode,
                source=AppointmentSource.walk_in,
                channel=BookingChannel.clinic,
                commission=0,
                status=AppointmentStatus.checked_in,
                visit_date=live.visit_date,
                token_no=live.token_no,
                fee=0,
                reason="token reused after cancellation",
            )
        )
        await db.flush()  # must not raise


@pytest.mark.critical
async def test_walk_ins_never_take_a_token_a_scheduled_slot_can_reach(client):
    """P0-38. Scheduled bookings and walk-ins share uq_live_token, and a booking's token
    is its slot's position in the day. Walk-ins used to start at a fixed 101 counting
    only other walk-ins, so on a day with more than 100 slots -- 5-minute slots from
    09:00 to 18:00 is 108 -- the two collided: the walk-in failed every retry with a
    503, or the slot stayed on offer but could never be booked.

    This books the exact token the old code would have handed the next walk-in, then
    registers one at the desk.
    """
    from datetime import datetime, time, timedelta

    from sqlalchemy import delete, update

    from app.models import Practice, ScheduleRule
    from app.services.clock import today_local

    await login(client, "doctor", "doctor@docconnect.dev")
    pid = (await client.get("/api/doctor/queue")).json()["practice"]["id"]
    today = today_local()
    slots_today = (18 - 9) * 60 // 5  # 108

    async with SessionLocal() as db:
        practice = await db.get(Practice, pid)
        practice.slot_minutes = 5
        await db.execute(delete(ScheduleRule).where(ScheduleRule.practice_id == pid))
        db.add(ScheduleRule(practice_id=pid, weekday=today.weekday(), start_time=time(9), end_time=time(18)))
        # Free the slot times so the booking below cannot trip uq_live_slot instead.
        await db.execute(
            update(Appointment)
            .where(
                Appointment.practice_id == pid,
                Appointment.visit_date == today,
                Appointment.source == AppointmentSource.online,
            )
            .values(status=AppointmentStatus.cancelled)
        )
        last_walk_in = await db.scalar(
            select(func.max(Appointment.token_no)).where(
                Appointment.practice_id == pid,
                Appointment.visit_date == today,
                Appointment.source == AppointmentSource.walk_in,
            )
        )
        old_next = max(last_walk_in or 0, 100) + 1  # what the old code would pick
        assert old_next <= slots_today, "the scenario needs that token to be a real slot"

        someone = await db.scalar(select(PatientProfile.id).limit(1))
        start = datetime.combine(today, time(9)) + timedelta(minutes=5 * (old_next - 1))
        db.add(
            Appointment(
                code="DC-SLOT101",
                practice_id=pid,
                doctor_id=practice.doctor_id,
                patient_profile_id=someone,
                mode=practice.mode,
                source=AppointmentSource.online,
                channel=BookingChannel.marketplace,
                commission=0,
                status=AppointmentStatus.confirmed,
                visit_date=today,
                start_at=start,
                end_at=start + timedelta(minutes=5),
                token_no=old_next,
                fee=practice.fee,
                reason="booked slot whose token the old walk-in code would reuse",
            )
        )
        await db.commit()

    r = await client.post(
        "/api/doctor/walk-ins",
        json={"practice_id": pid, "name": "Late Arrival", "phone": "9876500099"},
    )
    assert r.status_code == 201, f"walk-in refused: {r.status_code} {r.text}"

    async with SessionLocal() as db:
        token = await db.scalar(
            select(Appointment.token_no)
            .join(PatientProfile, PatientProfile.id == Appointment.patient_profile_id)
            .where(Appointment.visit_date == today, PatientProfile.name == "Late Arrival")
        )
    assert token > slots_today, f"walk-in got token {token}, inside the {slots_today}-slot range"


# ---------------------------------------------------------------- P0-11


@pytest.mark.critical
async def test_a_new_prescription_is_a_draft(client):
    """The removed db.py shim gave prescriptions.status a server default of 'final',
    so a prescription the doctor had only drafted could be shown to the patient as
    released. A fresh row must be a draft with version 0."""
    await login(client, "doctor", "doctor@docconnect.dev")
    pid = (await client.get("/api/doctor/queue")).json()["practice"]["id"]
    r = await client.post("/api/doctor/queue/next", json={"practice_id": pid})
    serving = r.json()["queue"]["now_serving"]
    assert serving, "no patient in the room, so no prescription could be written"

    r = await client.put(
        f"/api/doctor/appointments/{serving['id']}/prescription",
        json={"diagnosis": "Draft only", "medicines": [{"name": "Cetirizine 10 mg"}]},
    )
    assert r.status_code == 200, r.text

    async with SessionLocal() as db:
        rx = await db.scalar(select(Prescription).where(Prescription.appointment_id == serving["id"]))
        assert rx.status == "draft", "an unsaved prescription must not read as shared"
        assert rx.version == 0
        assert rx.finalized_at is None

    # And the patient must not be shown it.
    await login(client, "patient", "patient@docconnect.dev")
    detail = (await client.get(f"/api/patient/appointments/{serving['id']}")).json()
    if detail.get("prescription") is not None:
        assert not detail["prescription"].get("medicines"), "draft leaked to the patient"
