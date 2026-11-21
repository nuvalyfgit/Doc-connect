"""End-to-end API flow on seeded demo data."""

import httpx
import pytest

from app.main import app
from app.seed import DEMO_PASSWORD, seed

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def client():
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def login(c, portal, email):
    r = await c.post(f"/api/auth/{portal}/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return r


async def test_portals_are_isolated(client):
    r = await client.post("/api/auth/doctor/login", json={"email": "patient@docconnect.dev", "password": DEMO_PASSWORD})
    assert r.status_code == 403
    await login(client, "patient", "patient@docconnect.dev")
    assert (await client.get("/api/patient/appointments")).status_code == 200
    assert (await client.get("/api/doctor/me")).status_code == 401
    assert (await client.get("/api/admin/overview")).status_code == 401


async def test_search_book_and_double_booking(client):
    r = await client.get("/api/doctors", params={"q": "skin"})
    results = r.json()["results"]
    assert results and all(d["specialty"]["slug"] == "dermatologist" for d in results)

    doc = results[0]
    practice = next(p for p in doc["practices"] if p["next_slots"])
    slot = practice["next_slots"][0]

    await login(client, "patient", "patient@docconnect.dev")
    profiles = (await client.get("/api/patient/profiles")).json()
    child = next(p for p in profiles if p["relation"] == "child")
    r = await client.post("/api/patient/appointments", json={"practice_id": practice["id"], "start_at": slot, "profile_id": child["id"]})
    assert r.status_code == 201, r.text
    appt = r.json()
    assert appt["code"].startswith("DC-")

    # same slot again, different family member -> conflict
    parent = next(p for p in profiles if p["relation"] == "parent")
    r = await client.post("/api/patient/appointments", json={"practice_id": practice["id"], "start_at": slot, "profile_id": parent["id"]})
    assert r.status_code == 409

    detail = (await client.get(f"/api/patient/appointments/{appt['id']}")).json()
    assert detail["status"] == "confirmed"

    r = await client.post(f"/api/patient/appointments/{appt['id']}/cancel", json={})
    assert r.json()["status"] == "cancelled"


async def test_doctor_queue_and_prescription(client):
    await login(client, "doctor", "doctor@docconnect.dev")
    q = (await client.get("/api/doctor/queue")).json()
    pid = q["practice"]["id"]
    r = await client.post("/api/doctor/walk-ins", json={"practice_id": pid, "name": "Test Walkin"})
    assert r.status_code == 201
    waiting = r.json()["queue"]["waiting"]
    assert any(w["name"] == "Test Walkin" for w in waiting)
    # ETAs never go backwards along the line
    etas = [w["eta"] for w in waiting]
    assert etas == sorted(etas)

    r = await client.post("/api/doctor/queue/next", json={"practice_id": pid})
    serving = r.json()["queue"]["now_serving"]
    assert serving
    r = await client.put(
        f"/api/doctor/appointments/{serving['id']}/prescription",
        json={"diagnosis": "Contact dermatitis", "medicines": [{"name": "Cetirizine 10 mg", "frequency": "Night", "duration": "5 days"}]},
    )
    assert r.status_code == 200 and r.json()["medicines"][0]["name"] == "Cetirizine 10 mg"


async def test_admin_scopes(client):
    await login(client, "admin", "clinic@docconnect.dev")
    clinics = (await client.get("/api/admin/clinics")).json()
    assert len(clinics) == 1
    pending = (await client.get("/api/admin/doctors", params={"status": "pending"})).json()
    assert pending == []  # pending doctors aren't attached to this clinic
    r = await client.post("/api/admin/clinics", json={"name": "XY", "address": "Y road", "locality": "Baner", "city": "Pune"})
    assert r.status_code == 403

    await client.post("/api/auth/admin/logout")
    await login(client, "admin", "admin@docconnect.dev")
    pending = (await client.get("/api/admin/doctors", params={"status": "pending"})).json()
    assert len(pending) == 2
    r = await client.post(f"/api/admin/doctors/{pending[0]['id']}/verification", json={"status": "verified"})
    assert r.json()["verification_status"] == "verified"
    ov = (await client.get("/api/admin/overview")).json()
    assert len(ov["daily"]) == 14 and ov["doctors"] >= 13
