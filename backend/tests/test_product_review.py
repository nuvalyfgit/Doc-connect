"""Server behaviour added for the product review of 4 December 2026.

Each test names the review item it pins. Mail is captured at the transport, as in
test_email_verification.py, because doctors join with an emailed code.
"""

import re
from datetime import date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import (
    Appointment,
    AuditLog,
    Doctor,
    OgdHospital,
    Practice,
    Specialty,
    User,
    Workplace,
    WorkplaceStatus,
)
from app.seed import DEMO_PASSWORD, seed
from app.services import mailer, ratelimit
from app.services import verification as v

pytestmark = pytest.mark.asyncio

DOCTOR_PW = "Doctor-Passw0rd!x7Qz"
FACILITY = {
    "kind": "clinic",
    "name": "Sunrise Clinic",
    "address": "12 Lake Road",
    "locality": "Adyar",
    "state": "Tamil Nadu",
    "district": "Chennai",
    "pincode": "600020",
    "reception_email": "front.desk@sunrise.example",
}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr(get_settings(), "password_breach_check", False)
    ratelimit._local.clear()


@pytest.fixture
def outbox(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.test")
    monkeypatch.setattr(s, "smtp_from", "NuvaLyf <no-reply@nuvalyf.test>")
    sent: list = []
    monkeypatch.setattr(mailer, "_deliver", lambda _s, msg: sent.append(msg))
    return sent


@pytest.fixture
async def client(outbox):
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def code_in(msg) -> str:
    body = msg.get_body(preferencelist=("plain",)).get_content()
    found = re.search(r"\b(\d{6})\b", body)
    assert found, body
    return found.group(1)


async def login(c, portal: str, email: str):
    r = await c.post(f"/api/auth/{portal}/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text


async def new_doctor(c, outbox, email: str = "kavya@example.com", reg: str = "TN-55501") -> dict:
    """A doctor who joined by email and filled in gate I, signed in as them."""
    r = await c.post(
        "/api/auth/doctor/join", json={"full_name": "Kavya Iyer", "email": email, "password": DOCTOR_PW}
    )
    assert r.status_code == 202, r.text
    r = await c.post(
        "/api/auth/doctor/email-code/verify",
        json={"verification_token": r.json()["verification_token"], "code": code_in(outbox[-1])},
    )
    assert r.status_code == 200, r.text
    async with SessionLocal() as db:
        specialty = await db.scalar(
            select(Specialty.id).where(Specialty.slug.notin_(["dentist", "homoeopath"])).limit(1)
        )
    r = await c.put(
        "/api/doctor/onboarding/identity",
        json={
            "full_name": "Kavya Iyer",
            "system_of_medicine": "allopathy",
            "specialty_id": specialty,
            "title": "MBBS",
            "registration_no": reg,
            "council": v.councils("allopathy")[0],
            "experience_years": 6,
            "languages": ["English", "Tamil"],
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


async def add_facility(c, **over) -> dict:
    r = await c.post("/api/doctor/onboarding/workplaces", json={**FACILITY, **over})
    assert r.status_code == 201, r.text
    return r.json()["workplaces"][-1]


async def make_bookable(workplace_id: int) -> None:
    """As if our team had verified the doctor and the facility, and reception confirmed."""
    async with SessionLocal() as db:
        w = await db.get(Workplace, workplace_id)
        d = await db.get(Doctor, w.doctor_id)
        d.profile_status = "verified"
        w.status = WorkplaceStatus.verified
        w.confirm_status = "approved"
        await v.refresh_badge(db, d)
        await db.commit()


def edit_body(w: dict, **over) -> dict:
    body = {
        "name": w["clinic"]["name"],
        "address": w["clinic"]["address"],
        "locality": w["clinic"]["locality"],
        "state": w["state"],
        "district": w["district"],
        "pincode": w["pincode"],
        "reception_phone": w["reception_phone"],
        "reception_email": w["reception_email"],
        "rohini_id": w["rohini_id"],
    }
    return {**body, **over}


# ---------------------------------------------------------------- 2.3 password rules


class TestPasswordPolicy:
    async def test_each_portal_states_its_rule(self, client):
        assert (await client.get("/api/auth/patient/password-policy")).json()["min_length"] == 10
        for portal in ("doctor", "admin"):
            assert (await client.get(f"/api/auth/{portal}/password-policy")).json()["min_length"] == 12

    async def test_a_short_password_gets_the_reason_not_a_schema_error(self, client, outbox):
        r = await client.post(
            "/api/auth/patient/register",
            json={"full_name": "Asha Rao", "email": "asha@example.com", "password": "Short-1a!"},
        )
        assert r.status_code == 422
        assert r.json()["detail"] == "Use at least 10 characters."
        assert outbox == []


# ---------------------------------------------------------------- 2.7 family members


class TestFamily:
    async def test_add_edit_remove(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        r = await client.post(
            "/api/patient/profiles",
            json={"name": "  Riya   Rao ", "relation": "child", "date_of_birth": "2019-04-02"},
        )
        assert r.status_code == 201, r.text
        kid = r.json()
        assert kid["name"] == "Riya Rao"

        r = await client.put(
            f"/api/patient/profiles/{kid['id']}",
            json={"name": "Riya Rao", "relation": "child", "gender": "female", "date_of_birth": "2019-04-03"},
        )
        assert r.status_code == 200 and r.json()["gender"] == "female"

        assert (await client.delete(f"/api/patient/profiles/{kid['id']}")).status_code == 204
        ids = [p["id"] for p in (await client.get("/api/patient/profiles")).json()]
        assert kid["id"] not in ids
        async with SessionLocal() as db:
            actions = set(await db.scalars(select(AuditLog.action).where(AuditLog.action.like("profile.%"))))
        assert {"profile.added", "profile.updated", "profile.removed"} <= actions

    async def test_bad_details_are_refused(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        future = (date.today() + timedelta(days=2)).isoformat()
        for body in (
            {"name": "Riya", "relation": "self"},
            {"name": "Riya", "relation": "child", "date_of_birth": future},
            {"name": "Riya", "relation": "child", "date_of_birth": "1850-01-01"},
            {"name": "  R  ", "relation": "child"},
        ):
            r = await client.post("/api/patient/profiles", json=body)
            assert r.status_code == 422, body

    async def test_you_stay_you(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        profiles = (await client.get("/api/patient/profiles")).json()
        me = next(p for p in profiles if p["relation"] == "self")
        other = next(p for p in profiles if p["relation"] != "self")
        assert (await client.delete(f"/api/patient/profiles/{me['id']}")).status_code == 422
        r = await client.put(
            f"/api/patient/profiles/{me['id']}", json={"name": me["name"], "relation": "spouse"}
        )
        assert r.status_code == 422
        r = await client.put(
            f"/api/patient/profiles/{other['id']}", json={"name": other["name"], "relation": "self"}
        )
        assert r.status_code == 422

    async def test_someone_with_visits_on_record_is_kept(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        kid = (
            await client.post("/api/patient/profiles", json={"name": "Riya Rao", "relation": "child"})
        ).json()
        results = (await client.get("/api/doctors")).json()["results"]
        practice = next(
            p for d in results for p in d["practices"] if p["next_slots"] and p["mode"] != "video"
        )
        r = await client.post(
            "/api/patient/appointments",
            json={
                "practice_id": practice["id"],
                "start_at": practice["next_slots"][0],
                "profile_id": kid["id"],
            },
        )
        assert r.status_code == 201, r.text
        r = await client.delete(f"/api/patient/profiles/{kid['id']}")
        assert r.status_code == 409 and "visits on record" in r.json()["detail"]

    async def test_another_accounts_member_is_not_found(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        kid = (
            await client.post("/api/patient/profiles", json={"name": "Riya Rao", "relation": "child"})
        ).json()
        await client.post("/api/auth/patient/logout")
        async with SessionLocal() as db:
            other = await db.scalar(
                select(User.email).where(User.email.like("%@example.com"), User.role == "patient").limit(1)
            )
        await login(client, "patient", other)
        assert (await client.delete(f"/api/patient/profiles/{kid['id']}")).status_code == 404
        r = await client.put(f"/api/patient/profiles/{kid['id']}", json={"name": "X Y", "relation": "child"})
        assert r.status_code == 404


# ---------------------------------------------------------------- 3.10 reception contact


class TestReceptionContact:
    async def test_the_doctors_own_email_is_refused(self, client, outbox):
        await new_doctor(client, outbox)
        r = await client.post(
            "/api/doctor/onboarding/workplaces", json={**FACILITY, "reception_email": "Kavya@Example.com"}
        )
        assert r.status_code == 422 and "not yours" in r.json()["detail"]

    async def test_another_doctors_email_is_refused(self, client, outbox):
        await new_doctor(client, outbox)
        r = await client.post(
            "/api/doctor/onboarding/workplaces", json={**FACILITY, "reception_email": "doctor@docconnect.dev"}
        )
        assert r.status_code == 422 and "doctor's account" in r.json()["detail"]

    async def test_admins_see_older_facilities_that_reach_the_doctor(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        async with SessionLocal() as db:
            row = await db.get(Workplace, w["id"])
            row.reception_email = "kavya@example.com"  # saved before the rule existed
            await db.commit()
        await client.post("/api/auth/doctor/logout")
        await login(client, "admin", "admin@docconnect.dev")
        found = (await client.get("/api/admin/doctors", params={"q": "kavya"})).json()
        flags = [x["contact_is_doctors"] for d in found for x in d["workplaces"]]
        assert flags == [True]


# ---------------------------------------------------------------- 3.3 editing a facility


class TestEditFacility:
    async def test_the_locality_changes_at_once_and_bookings_go_on(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        await make_bookable(w["id"])
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}", json=edit_body(w, locality="Besant Nagar")
        )
        assert r.status_code == 200, r.text
        after = r.json()["workplaces"][0]
        assert after["clinic"]["locality"] == "Besant Nagar"
        assert after["bookable"] and after["status"] == "verified" and after["confirm_status"] == "approved"
        assert r.json()["status"] == "verified"

    async def test_a_new_name_is_checked_again(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        await make_bookable(w["id"])
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}", json=edit_body(w, name="Moonrise Clinic")
        )
        assert r.status_code == 200, r.text
        after = r.json()["workplaces"][0]
        assert after["clinic"]["name"] == "Moonrise Clinic"
        # Gate II goes back to our team, and gate III to the reception: they checked
        # and confirmed a different facility.
        assert after["status"] == "in_review" and after["confirm_status"] == "sent"
        assert not after["bookable"] and r.json()["status"] == "pending"
        async with SessionLocal() as db:
            assert not (await db.get(Practice, w["practice"]["id"])).is_active
        await client.post("/api/auth/doctor/logout")
        await login(client, "admin", "admin@docconnect.dev")
        review = (await client.get("/api/admin/doctors", params={"queue": "review"})).json()
        assert any(d["name"] == "Dr. Kavya Iyer" for d in review)

    async def test_a_new_reception_contact_confirms_again(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        await make_bookable(w["id"])
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}",
            json=edit_body(w, reception_email="manager@sunrise.example"),
        )
        assert r.status_code == 200, r.text
        after = r.json()["workplaces"][0]
        assert after["status"] == "verified"  # the facility itself is unchanged
        assert after["confirm_status"] == "sent" and after["reception_email"] == "manager@sunrise.example"
        assert not after["bookable"]

    async def test_the_new_contact_must_not_be_the_doctor(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}",
            json=edit_body(w, reception_email="kavya@example.com"),
        )
        assert r.status_code == 422

    async def test_rechecks_are_capped(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        for i in range(3):
            r = await client.put(
                f"/api/doctor/onboarding/workplaces/{w['id']}",
                json=edit_body(w, reception_email=f"desk{i}@sunrise.example"),
            )
            assert r.status_code == 200, r.text
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}",
            json=edit_body(w, reception_email="desk9@sunrise.example"),
        )
        assert r.status_code == 429
        # A change that needs no re-check is still allowed.
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}",
            json=edit_body(w, reception_email="desk2@sunrise.example", locality="Mylapore"),
        )
        assert r.status_code == 200, r.text

    async def test_a_hospital_from_the_national_list_keeps_its_name(self, client, outbox):
        await new_doctor(client, outbox)
        async with SessionLocal() as db:
            ogd = OgdHospital(
                name="Government General Hospital",
                state="Tamil Nadu",
                district="Chennai",
                pincode="600003",
                address="Park Town",
            )
            db.add(ogd)
            await db.commit()
            ogd_id = ogd.id
        w = await add_facility(
            client,
            kind="public_hospital",
            name="x" * 5,
            address="Park Town",
            pincode="600003",
            ogd_hospital_id=ogd_id,
        )
        assert w["clinic"]["name"] == "Government General Hospital"
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}", json=edit_body(w, name="Another Hospital")
        )
        assert r.status_code == 422
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}",
            json=edit_body(w, reception_email="ms@ggh.example"),
        )
        assert r.status_code == 200, r.text
        assert r.json()["workplaces"][0]["status"] == "verified"

    async def test_only_your_own_facility(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        await client.post("/api/auth/doctor/logout")
        await new_doctor(client, outbox, email="arjun@example.com", reg="TN-55502")
        r = await client.put(
            f"/api/doctor/onboarding/workplaces/{w['id']}", json=edit_body(w, name="Taken Over Clinic")
        )
        assert r.status_code == 404
        async with SessionLocal() as db:
            assert (
                await db.scalar(select(func.count()).select_from(Workplace).where(Workplace.id == w["id"]))
                == 1
            )


# ---------------------------------------------------------------- 2.11 one person, one place at a time


async def open_slots(c) -> list[dict]:
    """Every free in-clinic slot of every listed doctor over the next week."""
    out = []
    for d in (await c.get("/api/doctors")).json()["results"]:
        for p in d["practices"]:
            if p["mode"] == "video":
                continue
            days = (await c.get(f"/api/doctors/{d['id']}/slots", params={"practice_id": p["id"]})).json()[
                "days"
            ]
            for day in days:
                for s in day["slots"]:
                    if s["available"]:
                        out.append(
                            {
                                "doctor": d["id"],
                                "practice": p["id"],
                                "clinic": (p.get("clinic") or {}).get("id"),
                                "start": datetime.fromisoformat(s["start"]),
                                "end": datetime.fromisoformat(s["end"]),
                                "iso": s["start"],
                            }
                        )
    return out


def pair(slots: list[dict], test) -> tuple[dict, dict]:
    for a in slots:
        for b in slots:
            if a["doctor"] != b["doctor"] and a["start"].date() == b["start"].date() and test(a, b):
                return a, b
    pytest.skip("the seeded schedules have no such pair of slots")


async def member(c, name: str) -> dict:
    """A new family member, so the demo account's own bookings can't get in the way."""
    r = await c.post("/api/patient/profiles", json={"name": name, "relation": "sibling"})
    assert r.status_code == 201, r.text
    return r.json()


async def book(c, slot: dict, profile_id: int):
    return await c.post(
        "/api/patient/appointments",
        json={"practice_id": slot["practice"], "start_at": slot["iso"], "profile_id": profile_id},
    )


class TestOverlappingVisits:
    async def test_the_same_person_cant_be_with_two_doctors_at_once(self, client):
        slots = await open_slots(client)
        a, b = pair(slots, lambda a, b: a["start"] <= b["start"] < a["end"])
        await login(client, "patient", "patient@docconnect.dev")
        me = await member(client, "Meera Rao")
        other = await member(client, "Kiran Rao")
        assert (await book(client, a, me["id"])).status_code == 201
        r = await book(client, b, me["id"])
        assert r.status_code == 409 and r.json()["detail"].startswith(
            "Meera Rao already has a visit with Dr."
        )
        # Someone else in the family can be booked for that time.
        assert (await book(client, b, other["id"])).status_code == 201

    async def test_in_person_visits_at_different_places_need_travel_time(self, client):
        slots = await open_slots(client)
        gap = timedelta(minutes=30)
        a, b = pair(
            slots, lambda a, b: a["clinic"] != b["clinic"] and a["end"] <= b["start"] < a["end"] + gap
        )
        await login(client, "patient", "patient@docconnect.dev")
        me = await member(client, "Meera Rao")
        assert (await book(client, a, me["id"])).status_code == 201
        r = await book(client, b, me["id"])
        assert r.status_code == 409 and "too close" in r.json()["detail"]

    async def test_a_cancelled_visit_frees_the_time(self, client):
        slots = await open_slots(client)
        a, b = pair(slots, lambda a, b: a["start"] <= b["start"] < a["end"])
        await login(client, "patient", "patient@docconnect.dev")
        me = await member(client, "Meera Rao")
        first = (await book(client, a, me["id"])).json()
        await client.post(f"/api/patient/appointments/{first['id']}/cancel", json={})
        assert (await book(client, b, me["id"])).status_code == 201


# ---------------------------------------------------------------- 3.9 one doctor, one place at a time


async def save_hours(c, practice_id: int, *rules: tuple[int, str, str]):
    return await c.put(
        f"/api/doctor/practices/{practice_id}/schedule",
        json={
            "rules": [{"weekday": d, "start_time": s, "end_time": e} for d, s, e in rules],
            "slot_minutes": 15,
            "fee": 500,
        },
    )


class TestSessionsAcrossFacilities:
    async def test_a_session_cant_overlap_one_at_another_facility(self, client, outbox):
        await new_doctor(client, outbox)
        a = await add_facility(client)
        b = await add_facility(client, name="Harbour Clinic", reception_email="desk@harbour.example")
        assert (await save_hours(client, a["practice"]["id"], (0, "10:00", "13:00"))).status_code == 200
        r = await save_hours(client, b["practice"]["id"], (2, "10:00", "12:00"), (0, "12:30", "14:00"))
        assert r.status_code == 422
        assert r.json()["detail"] == (
            "Mon 12:30 to 14:00 overlaps your session at Sunrise Clinic (Mon 10:00 to 13:00). Change one of them."
        )
        # Back to back is fine, and so is the same time on another day.
        r = await save_hours(client, b["practice"]["id"], (2, "10:00", "12:00"), (0, "13:00", "15:00"))
        assert r.status_code == 200, r.text

    async def test_the_seeded_schedules_have_no_clashes(self, client):
        """The same rule over saved data: no stored in-person schedule breaks it. (Video
        hours do overlap clinic hours in the demo data, by design; see review 3.8.)"""
        from sqlalchemy.orm import selectinload

        async with SessionLocal() as db:
            practices = list(
                await db.scalars(
                    select(Practice).where(Practice.mode != "video").options(selectinload(Practice.rules))
                )
            )
        by_doctor: dict[int, list] = {}
        for p in practices:
            by_doctor.setdefault(p.doctor_id, []).extend((p.id, r) for r in p.rules)
        clashes = [
            (doctor, pa, pb)
            for doctor, rules in by_doctor.items()
            for pa, a in rules
            for pb, b in rules
            if pa < pb and a.weekday == b.weekday and a.start_time < b.end_time and b.start_time < a.end_time
        ]
        assert clashes == []


# ---------------------------------------------------------------- 3.6 vitals


VITALS = {
    "bp_systolic": 128,
    "bp_diastolic": 84,
    "pulse": 76,
    "temperature_f": 99.14,
    "spo2": 98,
    "weight_kg": 70,
    "height_cm": 175,
    "blood_sugar": 112,
    "sugar_timing": "fasting",
}


async def walk_in_visit(c) -> int:
    await login(c, "doctor", "doctor@docconnect.dev")
    pid = (await c.get("/api/doctor/queue")).json()["practice"]["id"]
    r = await c.post("/api/doctor/walk-ins", json={"practice_id": pid, "name": "Vitals Walkin"})
    assert r.status_code == 201, r.text
    return next(w["id"] for w in r.json()["queue"]["waiting"] if w["name"] == "Vitals Walkin")


class TestVitals:
    async def test_recorded_with_the_prescription(self, client):
        appt = await walk_in_visit(client)
        r = await client.put(
            f"/api/doctor/appointments/{appt}/prescription",
            json={"diagnosis": "Viral fever", "vitals": VITALS},
        )
        assert r.status_code == 200, r.text
        v = r.json()["vitals"]
        assert v["temperature_f"] == 99.1 and v["bmi"] == 22.9 and v["sugar_timing"] == "fasting"
        # A save that doesn't mention vitals keeps them; an explicit empty set clears them.
        r = await client.put(
            f"/api/doctor/appointments/{appt}/prescription", json={"diagnosis": "Viral fever"}
        )
        assert r.json()["vitals"]["pulse"] == 76
        r = await client.put(
            f"/api/doctor/appointments/{appt}/prescription", json={"diagnosis": "Viral fever", "vitals": {}}
        )
        assert r.json()["vitals"] == {}

    async def test_impossible_numbers_are_refused(self, client):
        appt = await walk_in_visit(client)
        for bad, words in (
            ({"pulse": 720}, "Pulse should be between 20 and 250"),
            ({"weight_kg": 7000}, "Weight should be between"),
            ({"bp_systolic": 120}, "Enter both blood pressure numbers"),
            ({"bp_systolic": 80, "bp_diastolic": 120}, "should be the higher one"),
        ):
            r = await client.put(
                f"/api/doctor/appointments/{appt}/prescription", json={"diagnosis": "x", "vitals": bad}
            )
            assert r.status_code == 422 and words in r.text, (bad, r.text)

    async def test_the_patient_sees_them_once_shared(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        kid = await member(client, "Vitals Rao")
        await client.post("/api/auth/patient/logout")
        await login(client, "doctor", "doctor@docconnect.dev")
        me = (await client.get("/api/doctor/me")).json()
        await client.post("/api/auth/doctor/logout")
        doc = (await client.get(f"/api/doctors/{me['id']}")).json()
        practice = next(p for p in doc["practices"] if p["mode"] != "video")
        days = (
            await client.get(f"/api/doctors/{me['id']}/slots", params={"practice_id": practice["id"]})
        ).json()
        slot = next(s for d in days["days"] for s in d["slots"] if s["available"])
        await login(client, "patient", "patient@docconnect.dev")
        r = await client.post(
            "/api/patient/appointments",
            json={"practice_id": practice["id"], "start_at": slot["start"], "profile_id": kid["id"]},
        )
        assert r.status_code == 201, r.text
        appt = r.json()["id"]
        await client.post("/api/auth/patient/logout")

        await login(client, "doctor", "doctor@docconnect.dev")
        await client.put(
            f"/api/doctor/appointments/{appt}/prescription",
            json={"diagnosis": "Viral fever", "vitals": VITALS},
        )
        assert (await client.post(f"/api/doctor/appointments/{appt}/prescription/share")).status_code == 200
        # Edited after sharing: the patient keeps seeing the shared version's vitals.
        await client.put(
            f"/api/doctor/appointments/{appt}/prescription",
            json={"diagnosis": "Viral fever", "vitals": {**VITALS, "pulse": 90}},
        )
        await client.post("/api/auth/doctor/logout")

        await login(client, "patient", "patient@docconnect.dev")
        rx = (await client.get(f"/api/patient/appointments/{appt}")).json()["prescription"]
        assert rx["vitals"]["pulse"] == 76 and rx["vitals"]["bmi"] == 22.9

    async def test_versions_shared_before_vitals_still_read(self):
        from types import SimpleNamespace

        from app.serializers import shared_prescription

        rx = SimpleNamespace(status="draft", version=1, finalized_at=None)
        old = {"diagnosis": "Old", "medicines": [], "tests": [], "advice": "", "follow_up_date": None}
        assert shared_prescription(rx, old)["vitals"] == {}


# ---------------------------------------------------------------- 2.4 the visits page loads what it shows


class TestVisitsPaging:
    async def test_upcoming_and_past_pages_add_up_to_everything(self, client):
        await login(client, "patient", "patient@docconnect.dev")
        everything = (await client.get("/api/patient/appointments")).json()
        upcoming = (await client.get("/api/patient/appointments", params={"scope": "upcoming"})).json()
        past, offset = [], 0
        while True:
            page = (
                await client.get(
                    "/api/patient/appointments", params={"scope": "past", "limit": 50, "offset": offset}
                )
            ).json()
            past += page
            offset += 50
            if len(page) < 50:
                break
        assert len(everything) > 50, "the demo account should have enough history to page through"
        assert sorted(a["id"] for a in upcoming + past) == sorted(a["id"] for a in everything)
        today = date.today().isoformat()
        assert all(
            a["status"] in ("confirmed", "checked_in", "in_consult") and a["visit_date"] >= today
            for a in upcoming
        )
        assert [a["visit_date"] for a in upcoming] == sorted(a["visit_date"] for a in upcoming)
        assert [a["visit_date"] for a in past] == sorted((a["visit_date"] for a in past), reverse=True)
        first = (await client.get("/api/patient/appointments", params={"scope": "past"})).json()
        assert len(first) == 20


# ---------------------------------------------------------------- 2.1 map pin for travel estimates


class TestMapPin:
    async def test_set_at_once_and_shown_to_patients(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        await make_bookable(w["id"])
        url = f"/api/doctor/onboarding/workplaces/{w['id']}"
        r = await client.put(url, json=edit_body(w, latitude=13.0827, longitude=80.2707))
        assert r.status_code == 200, r.text
        after = r.json()["workplaces"][0]
        assert (after["clinic"]["latitude"], after["clinic"]["longitude"]) == (13.0827, 80.2707)
        assert after["bookable"] and after["confirm_status"] == "approved"  # no re-check for a pin
        # Leaving the pin out of a save keeps it.
        r = await client.put(url, json=edit_body(w, locality="Egmore"))
        assert r.json()["workplaces"][0]["clinic"]["latitude"] == 13.0827
        doctor_id = (await client.get("/api/doctor/me")).json()["id"]
        public = (await client.get(f"/api/doctors/{doctor_id}")).json()
        clinic = next(p["clinic"] for p in public["practices"] if p["clinic"])
        assert (clinic["latitude"], clinic["longitude"]) == (13.0827, 80.2707)

    async def test_half_a_pin_or_one_outside_india_is_refused(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        url = f"/api/doctor/onboarding/workplaces/{w['id']}"
        assert (await client.put(url, json=edit_body(w, latitude=13.08))).status_code == 422
        assert (await client.put(url, json=edit_body(w, latitude=51.5, longitude=-0.12))).status_code == 422


# ---------------------------------------------------------------- 3.1 the reception's link by email


def emails_to(outbox, address: str) -> list:
    return [m for m in outbox if m["To"] == address]


class TestReceptionLinkByEmail:
    async def test_the_link_is_emailed_and_works(self, client, outbox):
        await new_doctor(client, outbox)
        w = await add_facility(client)
        assert w["link_channel"] == "email" and w["confirm_status"] == "sent"
        [msg] = emails_to(outbox, "front.desk@sunrise.example")
        assert "Kavya Iyer" in msg["Subject"] and "Sunrise Clinic" in msg["Subject"]
        body = msg.get_body(preferencelist=("plain",)).get_content()
        link = re.search(r"http://localhost:3000/confirm/(\S+)", body)
        assert link, body
        r = await client.post(f"/api/workplace-confirm/{link.group(1)}", json={"decision": "approve"})
        assert r.status_code == 200 and r.json()["status"] == "approved"
        # Resending to a confirmed facility sends nothing more.
        r = await client.post(f"/api/doctor/onboarding/workplaces/{w['id']}/resend")
        assert r.status_code == 409 and len(emails_to(outbox, "front.desk@sunrise.example")) == 1

    async def test_a_phone_alone_reaches_nobody_yet_and_says_so(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "otp_dev_echo", False)
        await new_doctor(client, outbox)
        sent_before = len(outbox)
        w = await add_facility(client, reception_email=None, reception_phone="9876501234")
        assert w["link_channel"] == "none" and len(outbox) == sent_before

    async def test_a_mail_failure_does_not_lose_the_facility(self, client, outbox, monkeypatch):
        await new_doctor(client, outbox)

        def refuse(_s, _msg):
            raise mailer.MailFailed("smtp.test refused")

        monkeypatch.setattr(mailer, "_deliver", refuse)
        w = await add_facility(client)
        assert w["confirm_status"] == "sent"  # the doctor can resend; our team can phone


# ---------------------------------------------------------------- 3.8 video consult terms


class TestVideoTerms:
    async def test_off_for_the_platform_says_so_and_refuses(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", "waitlist,doctor_self_serve_onboarding")
        await new_doctor(client, outbox)
        r = await client.get("/api/doctor/video")
        assert r.json() == {"available": False, "terms_accepted": False, "practice": None, "verified": False}
        r = await client.post("/api/doctor/practices/video", json={"fee": 300, "accept_terms": True})
        assert r.status_code == 503

    async def test_the_terms_are_accepted_before_video_is_switched_on(self, client, outbox, monkeypatch):
        monkeypatch.setattr(
            get_settings(), "enabled_features", "waitlist,video_consults,doctor_self_serve_onboarding"
        )
        await new_doctor(client, outbox)
        r = await client.post("/api/doctor/practices/video", json={"fee": 300})
        assert r.status_code == 422 and r.json()["detail"] == "Read and accept the telemedicine terms first"
        assert (await client.get("/api/doctor/video")).json()["practice"] is None

        r = await client.post("/api/doctor/practices/video", json={"fee": 300, "accept_terms": True})
        assert r.status_code == 201, r.text
        status = (await client.get("/api/doctor/video")).json()
        assert status["available"] and status["terms_accepted"]
        assert status["practice"]["fee"] == 300
        async with SessionLocal() as db:
            audited = await db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "doctor.telemedicine_terms")
            )
        assert audited == 1
        r = await client.post("/api/doctor/practices/video", json={"fee": 300, "accept_terms": True})
        assert r.status_code == 409

    async def test_a_free_video_consult_is_allowed(self, client, outbox, monkeypatch):
        monkeypatch.setattr(
            get_settings(), "enabled_features", "waitlist,video_consults,doctor_self_serve_onboarding"
        )
        await new_doctor(client, outbox)
        r = await client.post("/api/doctor/practices/video", json={"fee": 0, "accept_terms": True})
        assert r.status_code == 201, r.text
        assert (await client.get("/api/doctor/video")).json()["practice"]["fee"] == 0


# ---------------------------------------------------------------- 4.1 front desk

DESK_ON = "waitlist,reception_desk"
DESK_EMAIL = "meena.desk@clinic.example"
DESK_PW = "Desk-Passw0rd!x7Qz"


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def invite_link(doc, outbox, email: str = DESK_EMAIL) -> str:
    r = await doc.post("/api/doctor/desk", json={"email": email})
    assert r.status_code == 201, r.text
    body = emails_to(outbox, email)[-1].get_body(preferencelist=("plain",)).get_content()
    found = re.search(r"/desk/join\?token=(\S+)", body)
    assert found, body
    return found.group(1)


async def join_desk(desk, token: str):
    return await desk.post(
        "/api/auth/desk/invite/accept", json={"token": token, "full_name": "Meena Desk", "password": DESK_PW}
    )


async def ids(email: str) -> tuple[int, int]:
    """(user id, doctor id) for a doctor's email."""
    async with SessionLocal() as db:
        d = await db.scalar(select(Doctor).join(User, User.id == Doctor.user_id).where(User.email == email))
        return d.user_id, d.id


class TestFrontDesk:
    async def test_off_by_default(self, client, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", "waitlist")
        await login(client, "doctor", "doctor@docconnect.dev")
        r = await client.get("/api/doctor/desk")
        assert r.json() == {"available": False, "staff": []}
        r = await client.post("/api/doctor/desk", json={"email": DESK_EMAIL})
        assert r.status_code == 503

    async def test_invite_join_and_run_the_line(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", DESK_ON)
        await login(client, "doctor", "doctor@docconnect.dev")
        doctor_user, doctor_id = await ids("doctor@docconnect.dev")
        token = await invite_link(client, outbox)
        assert (await client.get("/api/doctor/desk")).json()["staff"][0]["status"] == "invited"

        async with new_client() as desk:
            r = await desk.post("/api/auth/desk/invite/check", json={"token": token})
            assert r.status_code == 200 and r.json()["has_account"] is False
            assert r.json()["doctor_name"] == "Dr. Kavya Rao"
            r = await join_desk(desk, token)
            assert r.status_code == 200 and r.json()["user"]["role"] == "receptionist"
            desk_user = r.json()["user"]["id"]

            me = (await desk.get("/api/desk/me")).json()
            assert [d["id"] for d in me["doctors"]] == [doctor_id]
            assert all(p["mode"] == "in_clinic" for p in me["doctors"][0]["practices"])

            r = await desk.post(
                "/api/desk/walk-ins",
                json={
                    "doctor_id": doctor_id,
                    "practice_id": me["doctors"][0]["practices"][0]["id"],
                    "name": "Desk Walkin",
                },
            )
            assert r.status_code == 201, r.text
            assert any(w["name"] == "Desk Walkin" for w in r.json()["queue"]["waiting"])

            q = (await desk.get(f"/api/desk/queue?doctor_id={doctor_id}")).json()["queue"]
            booked = next(w for w in q["waiting"] if w["status"] == "confirmed")
            r = await desk.post(f"/api/desk/appointments/{booked['id']}/status", json={"action": "check_in"})
            assert r.status_code == 200, r.text
            row = next(w for w in r.json()["queue"]["waiting"] if w["id"] == booked["id"])
            assert row["status"] == "checked_in"
            r = await desk.post(f"/api/desk/appointments/{booked['id']}/status", json={"action": "undo"})
            assert r.status_code == 200, r.text

        # The trail names the receptionist, with the doctor they acted for.
        async with SessionLocal() as db:
            entry = await db.scalar(
                select(AuditLog).where(
                    AuditLog.action == "visit.check_in", AuditLog.entity_id == str(booked["id"])
                )
            )
        assert entry.actor_user_id == desk_user and entry.detail["on_behalf_of"] == doctor_user
        assert (await client.get("/api/doctor/desk")).json()["staff"][0]["status"] == "active"

    async def test_the_desk_cannot_do_the_doctors_work(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", DESK_ON)
        await login(client, "doctor", "doctor@docconnect.dev")
        _, doctor_id = await ids("doctor@docconnect.dev")
        token = await invite_link(client, outbox)
        async with new_client() as desk:
            assert (await join_desk(desk, token)).status_code == 200
            q = (await desk.get(f"/api/desk/queue?doctor_id={doctor_id}")).json()
            appt, practice = q["queue"]["waiting"][0]["id"], q["practice"]["id"]
            # Doctor endpoints don't know a desk session at all.
            assert (await desk.get("/api/doctor/queue")).status_code == 401
            assert (await desk.get(f"/api/doctor/appointments/{appt}")).status_code == 401
            # Calling in, finishing a consult and closing the day stay with the doctor.
            for action in ("start", "complete"):
                r = await desk.post(f"/api/desk/appointments/{appt}/status", json={"action": action})
                assert r.status_code == 422
            r = await desk.post(
                "/api/desk/queue/announce",
                json={"doctor_id": doctor_id, "practice_id": practice, "kind": "closed", "message": "Ill"},
            )
            assert r.status_code == 422
            # A late notice is fine.
            r = await desk.post(
                "/api/desk/queue/announce",
                json={"doctor_id": doctor_id, "practice_id": practice, "kind": "delay", "minutes": 20},
            )
            assert r.status_code == 200 and r.json()["queue"]["notice_active"]

        # Separate portals both ways.
        async with new_client() as other:
            r = await other.post("/api/auth/desk/login", json={"email": DESK_EMAIL, "password": DESK_PW})
            assert r.status_code == 200, r.text
            r = await other.post("/api/auth/doctor/login", json={"email": DESK_EMAIL, "password": DESK_PW})
            assert r.status_code == 403
            r = await other.post(
                "/api/auth/desk/login", json={"email": "doctor@docconnect.dev", "password": DEMO_PASSWORD}
            )
            assert r.status_code == 403

    async def test_another_doctors_line_is_off_limits(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", DESK_ON)
        await login(client, "doctor", "doctor@docconnect.dev")
        _, doctor_id = await ids("doctor@docconnect.dev")
        token = await invite_link(client, outbox)
        async with SessionLocal() as db:
            other_doctor, other_appt = (
                await db.execute(
                    select(Practice.doctor_id, Appointment.id)
                    .join(Appointment, Appointment.practice_id == Practice.id)
                    .where(Practice.doctor_id != doctor_id)
                    .limit(1)
                )
            ).one()
        async with new_client() as desk:
            assert (await join_desk(desk, token)).status_code == 200
            assert (await desk.get(f"/api/desk/queue?doctor_id={other_doctor}")).status_code == 403
            r = await desk.post(f"/api/desk/appointments/{other_appt}/status", json={"action": "check_in"})
            assert r.status_code == 403
            r = await desk.post(
                "/api/desk/walk-ins",
                json={"doctor_id": other_doctor, "practice_id": 1, "name": "Someone Else"},
            )
            assert r.status_code == 403

    async def test_removed_staff_lose_access_at_once(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", DESK_ON)
        await login(client, "doctor", "doctor@docconnect.dev")
        token = await invite_link(client, outbox)
        async with new_client() as desk:
            assert (await join_desk(desk, token)).status_code == 200
            assert (await desk.get("/api/desk/me")).status_code == 200
            member = (await client.get("/api/doctor/desk")).json()["staff"][0]["id"]
            r = await client.delete(f"/api/doctor/desk/{member}")
            assert r.status_code == 200 and r.json()["staff"] == []
            assert (await desk.get("/api/desk/me")).status_code == 401
            # And switching the feature off closes every desk, signed in or not.
        token = await invite_link(client, outbox, "second.desk@clinic.example")
        async with new_client() as desk:
            r = await desk.post(
                "/api/auth/desk/invite/accept",
                json={"token": token, "full_name": "Second Desk", "password": DESK_PW},
            )
            assert r.status_code == 200, r.text
            monkeypatch.setattr(get_settings(), "enabled_features", "waitlist")
            assert (await desk.get("/api/desk/me")).status_code == 503

    async def test_invitations_are_single_use_and_need_a_separate_email(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", DESK_ON)
        await login(client, "doctor", "doctor@docconnect.dev")
        r = await client.post("/api/doctor/desk", json={"email": "patient@docconnect.dev"})
        assert r.status_code == 409 and "separate work email" in r.json()["detail"]
        token = await invite_link(client, outbox)
        r = await client.post("/api/doctor/desk", json={"email": DESK_EMAIL.upper()})
        assert r.status_code == 409  # already invited, whatever the case
        async with new_client() as desk:
            r = await desk.post(
                "/api/auth/desk/invite/accept",
                json={"token": token, "full_name": "Meena Desk", "password": "short"},
            )
            assert r.status_code == 422  # the staff password rule applies
            assert (await join_desk(desk, token)).status_code == 200
            r = await join_desk(desk, token)
            assert r.status_code == 404 and "expired or was withdrawn" in r.json()["detail"]
