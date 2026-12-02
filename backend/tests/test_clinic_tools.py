"""Waiting-room TV, QR check-in, delay broadcast, waitlist and the doctor's own link."""

import httpx
import pytest

from app.main import app
from app.seed import DEMO_PASSWORD, seed

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def clients():
    await seed()
    t = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=t, base_url="http://test") as doc,
        httpx.AsyncClient(transport=t, base_url="http://test") as pat,
    ):
        for c, portal, email in (
            (doc, "doctor", "doctor@docconnect.dev"),
            (pat, "patient", "patient@docconnect.dev"),
        ):
            r = await c.post(f"/api/auth/{portal}/login", json={"email": email, "password": DEMO_PASSWORD})
            assert r.status_code == 200
        yield doc, pat


async def practice_id(doc) -> int:
    return (await doc.get("/api/doctor/queue")).json()["practice"]["id"]


async def test_tv_screen_shows_tokens_not_names(clients):
    doc, pat = clients
    pid = await practice_id(doc)
    r = await pat.get(f"/api/clinic-queue/{pid}")
    body = r.json()
    assert r.status_code == 200 and body["open"] is True
    assert body["next"] and "token" in body["next"][0]
    assert "Gopal" not in r.text  # walk-in name must never reach the public screen


async def test_qr_check_in_and_walk_in(clients):
    doc, pat = clients
    pid = await practice_id(doc)
    mine = [
        a
        for a in (await pat.get("/api/patient/appointments")).json()
        if a["practice_id"] == pid and a["status"] == "confirmed"
    ]
    assert mine
    r = await pat.post(f"/api/patient/appointments/{mine[0]['id']}/check-in")
    assert r.status_code == 200 and r.json()["status"] == "checked_in"
    # already in today's line for this doctor -> can't also join as a walk-in
    r = await pat.post("/api/patient/walk-in", json={"practice_id": pid})
    assert r.status_code == 409
    profiles = (await pat.get("/api/patient/profiles")).json()
    child = next(p for p in profiles if p["relation"] == "child")
    r = await pat.post(
        "/api/patient/walk-in", json={"practice_id": pid, "profile_id": child["id"], "reason": "rash"}
    )
    assert r.status_code == 201
    a = r.json()
    assert (
        a["source"] == "walk_in"
        and a["channel"] == "clinic"
        and a["commission"] == 0
        and a["token_no"] >= 101
    )


async def test_delay_broadcast_moves_eta_and_notifies(clients):
    doc, pat = clients
    pid = await practice_id(doc)
    before = (await doc.get("/api/doctor/queue")).json()["queue"]["waiting"]
    r = await doc.post(
        "/api/doctor/queue/announce",
        json={"practice_id": pid, "kind": "delay", "minutes": 45, "message": "Emergency at the hospital"},
    )
    q = r.json()["queue"]
    assert q["notice"] == "Emergency at the hospital" and q["delay_minutes"] >= 44
    assert q["waiting"][0]["eta"] > before[0]["eta"]
    inbox = (await pat.get("/api/patient/notifications")).json()
    assert inbox["unread"] >= 1 and inbox["items"][0]["kind"] == "delay"

    r = await doc.post("/api/doctor/queue/announce", json={"practice_id": pid, "kind": "clear"})
    assert r.json()["queue"]["notice"] is None


async def test_close_clinic_cancels_line(clients):
    doc, pat = clients
    pid = await practice_id(doc)

    # Closing the day cancels every booking in the line, so it is gated on typing CLOSE.
    r = await doc.post(
        "/api/doctor/queue/announce", json={"practice_id": pid, "kind": "closed", "message": "Power cut"}
    )
    assert r.status_code == 422, "closing the day must require the CLOSE confirmation"

    # The demo data puts a patient mid-consult whenever the clock falls inside the
    # doctor's hours, and closing the day is refused while someone is in the room --
    # correctly, since their visit would be cancelled from under them. So finish that
    # consult first, which is what the error message tells a doctor to do.
    #
    # Without this the test passes or fails depending on the time of day it runs, which
    # is the worst kind of test: green on a laptop at 3am, red in CI at noon.
    queue = (await doc.get(f"/api/doctor/queue?practice_id={pid}")).json()["queue"]
    serving = queue.get("now_serving")
    if serving:
        done = await doc.post(f"/api/doctor/appointments/{serving['id']}/status", json={"action": "complete"})
        assert done.status_code == 200, done.text

    r = await doc.post(
        "/api/doctor/queue/announce",
        json={"practice_id": pid, "kind": "closed", "message": "Power cut", "confirm": "CLOSE"},
    )
    assert r.status_code == 200, r.text
    q = r.json()["queue"]
    assert q["closed"] and q["waiting"] == []
    inbox = (await pat.get("/api/patient/notifications")).json()
    assert any(n["kind"] == "closed" for n in inbox["items"])
    assert (await pat.get(f"/api/clinic-queue/{pid}")).json()["open"] is False


async def test_waitlist_gets_freed_slot(clients):
    doc, pat = clients
    # The demo patient's parent waits for Dr. Kavya Rao; another patient cancels.
    pid = await practice_id(doc)
    profiles = (await pat.get("/api/patient/profiles")).json()
    parent = next(p for p in profiles if p["relation"] == "parent")
    detail = (await pat.get("/api/doctors/1")).json()
    assert detail["slug"] == "kavya-rao"
    slots = (await pat.get(f"/api/doctors/1/slots?practice_id={pid}&days=7")).json()["days"]
    day = next(d for d in slots if any(s["available"] for s in d["slots"]))
    r = await pat.post(
        "/api/patient/waitlist",
        json={"practice_id": pid, "latest_date": day["date"], "profile_id": parent["id"]},
    )
    assert r.status_code == 201

    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with other:
        await other.post(
            "/api/auth/patient/login", json={"email": "diya1@example.com", "password": DEMO_PASSWORD}
        )
        slot = next(s for s in day["slots"] if s["available"])
        r = await other.post(
            "/api/patient/appointments", json={"practice_id": pid, "start_at": slot["start"]}
        )
        assert r.status_code == 201, r.text
        await other.post(f"/api/patient/appointments/{r.json()['id']}/cancel", json={})

    inbox = (await pat.get("/api/patient/notifications")).json()
    assert any(n["kind"] == "slot_open" for n in inbox["items"])


async def test_doctor_link_has_zero_commission(clients):
    doc, pat = clients
    pid = await practice_id(doc)
    assert (await pat.get("/api/dr/kavya-rao")).status_code == 200
    profiles = (await pat.get("/api/patient/profiles")).json()
    parent = next(p for p in profiles if p["relation"] == "parent")
    slots = (await pat.get(f"/api/doctors/1/slots?practice_id={pid}&days=7")).json()["days"]
    slot = next(s for d in slots for s in d["slots"] if s["available"])
    r = await pat.post(
        "/api/patient/appointments",
        json={
            "practice_id": pid,
            "start_at": slot["start"],
            "profile_id": parent["id"],
            "via": "doctor_link",
        },
    )
    assert r.status_code == 201 and r.json()["channel"] == "doctor_link" and r.json()["commission"] == 0

    # by_channel_month counts COMPLETED visits since the 1st. This used to assert on it
    # straight after booking -- a booking that is not completed and so can never appear.
    # It passed only because the demo seed holds completed doctor-link visits from
    # earlier in the month, so it failed on the 1st of every month (found 2026-12-01).
    # Complete this booking, then check it is counted, at zero commission.
    from sqlalchemy import update

    from app.db import SessionLocal
    from app.models import Appointment, AppointmentStatus

    async with SessionLocal() as db:
        await db.execute(
            update(Appointment)
            .where(Appointment.id == r.json()["id"])
            .values(status=AppointmentStatus.completed)
        )
        await db.commit()

    stats = (await doc.get("/api/doctor/stats")).json()
    assert "doctor_link" in stats["by_channel_month"]
    assert stats["by_channel_month"]["doctor_link"]["commission"] == 0
    csv_text = (await doc.get("/api/doctor/patients/export")).text
    assert csv_text.startswith("name,phone,email,visits,last_visit")
