"""Continue with Google for patients (product review 2.5).

Google itself is replaced at one point only, the token endpoint
(google_oauth._post_token), so the state cookie, the ID-token checks, account
matching and the session are all the real code.
"""

import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import PatientProfile, User
from app.seed import seed
from app.services import google_oauth
from app.services.clock import now_local

pytestmark = pytest.mark.asyncio
CLIENT_ID = "test-client.apps.googleusercontent.com"


@pytest.fixture
def google(monkeypatch):
    """Google configured, with a stand-in token endpoint. Set `answer` to change what it says."""
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(s, "google_client_secret", "test-secret")
    monkeypatch.setattr(s, "google_redirect_uri", "")
    box: dict = {"claims": {}, "forms": []}

    async def token_endpoint(form):
        box["forms"].append(form)
        return {
            "id_token": jwt.encode(
                box["claims"], "stand-in-key-google-would-sign-with-rs256", algorithm="HS256"
            )
        }

    monkeypatch.setattr(google_oauth, "_post_token", token_endpoint)
    return box


@pytest.fixture
async def client():
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", follow_redirects=False) as c:
        yield c


async def begin(c, next_path: str = "/doctors/3?practice=4") -> dict:
    r = await c.get("/api/auth/patient/google/start", params={"next": next_path})
    assert r.status_code == 302
    url = urlsplit(r.headers["location"])
    assert url.netloc == "accounts.google.com"
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["client_id"] == CLIENT_ID and q["scope"] == "openid email profile"
    assert q["redirect_uri"] == "http://localhost:3000/api/auth/patient/google/callback"
    return q


def identity(q: dict, **over) -> dict:
    return {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": int(time.time()) + 300,
        "nonce": q["nonce"],
        "sub": "1234567890",
        "email": "Meera.Nair@Gmail.com",
        "email_verified": True,
        "name": "Meera Nair",
        **over,
    }


async def finish(c, q: dict, state: str | None = None):
    return await c.get(
        "/api/auth/patient/google/callback", params={"code": "one-time", "state": state or q["state"]}
    )


async def user(email: str) -> User | None:
    async with SessionLocal() as db:
        return await db.scalar(select(User).where(func.lower(User.email) == email))


async def test_hidden_and_closed_until_configured(client):
    assert (await client.get("/api/auth/patient/google")).json() == {"enabled": False}
    assert (await client.get("/api/auth/patient/google/start")).status_code == 404
    assert (await client.get("/api/auth/patient/google/callback")).status_code == 404


async def test_a_new_patient_is_created_and_signed_in(client, google):
    assert (await client.get("/api/auth/patient/google")).json() == {"enabled": True}
    q = await begin(client)
    google["claims"] = identity(q)
    r = await finish(client, q)
    assert r.status_code == 302 and r.headers["location"] == "/doctors/3?practice=4"
    assert client.cookies.get("dc_patient")
    assert google["forms"][0]["code"] == "one-time" and google["forms"][0]["client_secret"] == "test-secret"
    u = await user("meera.nair@gmail.com")
    assert u and u.full_name == "Meera Nair" and u.email_verified_at is not None
    async with SessionLocal() as db:
        assert (
            await db.scalar(select(PatientProfile.relation).where(PatientProfile.user_id == u.id)) == "self"
        )
    me = await client.get("/api/auth/patient/me")
    assert me.status_code == 200 and me.json()["user"]["email"] == "meera.nair@gmail.com"


async def test_an_existing_patient_signs_in_and_is_proved(client, google):
    async with SessionLocal() as db:
        u = await db.scalar(select(User).where(User.email == "patient@docconnect.dev"))
        u.email_verified_at = None
        await db.commit()
    q = await begin(client, "/appointments")
    google["claims"] = identity(q, email="patient@docconnect.dev")
    r = await finish(client, q)
    assert r.headers["location"] == "/appointments" and client.cookies.get("dc_patient")
    assert (await user("patient@docconnect.dev")).email_verified_at is not None


async def test_staff_addresses_are_sent_to_their_own_sign_in(client, google):
    for email in ("doctor@docconnect.dev", "admin@docconnect.dev"):
        q = await begin(client)
        google["claims"] = identity(q, email=email)
        r = await finish(client, q)
        assert r.headers["location"] == "/login?google=staff"
        assert not client.cookies.get("dc_patient") and not client.cookies.get("dc_doctor")


async def test_an_authenticator_is_never_skipped(client, google):
    async with SessionLocal() as db:
        u = await db.scalar(select(User).where(User.email == "patient@docconnect.dev"))
        u.totp_secret, u.totp_enabled_at = "JBSWY3DPEHPK3PXP", now_local()
        await db.commit()
    q = await begin(client)
    google["claims"] = identity(q, email="patient@docconnect.dev")
    r = await finish(client, q)
    assert r.headers["location"] == "/login?google=mfa" and not client.cookies.get("dc_patient")


async def test_a_forged_or_replayed_state_is_refused(client, google):
    q = await begin(client)
    google["claims"] = identity(q)
    r = await finish(client, q, state="someone-elses-state")
    assert r.headers["location"] == "/login?google=expired" and google["forms"] == []
    client.cookies.clear()
    r = await finish(client, q)
    assert r.headers["location"] == "/login?google=expired"


@pytest.mark.parametrize(
    "bad",
    [
        {"aud": "another-app.apps.googleusercontent.com"},
        {"iss": "https://evil.example"},
        {"exp": int(time.time()) - 10},
        {"nonce": "replayed"},
        {"email_verified": False},
        {"email": ""},
    ],
)
async def test_the_id_token_is_checked(client, google, bad):
    q = await begin(client)
    google["claims"] = identity(q, **bad)
    r = await finish(client, q)
    assert r.headers["location"] == "/login?google=failed"
    assert not client.cookies.get("dc_patient")
    assert await user("meera.nair@gmail.com") is None


async def test_next_never_leaves_the_site(client, google):
    q = await begin(client, "//evil.example/phish")
    google["claims"] = identity(q)
    r = await finish(client, q)
    assert r.headers["location"] == "/appointments"


async def test_cancelling_at_google_comes_back_quietly(client, google):
    await begin(client)
    r = await client.get("/api/auth/patient/google/callback", params={"error": "access_denied"})
    assert r.headers["location"] == "/login?google=cancelled"
