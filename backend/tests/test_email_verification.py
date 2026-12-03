"""Email verification at sign-up (and for older unverified accounts at sign-in).

The rule these pin: nobody reaches the patient or doctor portal with an email address
that has not been proved by an emailed code. Sign-up creates nothing until the code is
entered; an older account with an unproved address gets a code at its next sign-in;
after that, the password alone. Administrators are exempt (password + authenticator).
Mobile codes are switched off until an SMS provider exists.

Mail is captured at the transport (mailer._deliver), so every test here goes through
the real message-building and code-sending path and reads the code out of the email.
"""

import re
import smtplib
from datetime import timedelta
from typing import ClassVar

import httpx
import pytest
from sqlalchemy import func, select, update

from app.config import Settings, get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Consent, Doctor, EmailCode, OutboxEvent, PatientProfile, Role, Specialty, User
from app.seed import DEMO_PASSWORD, seed
from app.services import email_codes, mailer, ratelimit
from app.services.clock import now_local
from app.startup_checks import collect_problems

pytestmark = pytest.mark.asyncio

PATIENT_PW = "Patient-Passw0rd!x7"
DOCTOR_PW = "Doctor-Passw0rd!x7Qz"  # staff rules: 12+ characters, three classes


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """No network (breach check), and a fresh per-IP rate-limit budget per test: these
    tests sign up far more often than one person could in an hour."""
    monkeypatch.setattr(get_settings(), "password_breach_check", False)
    ratelimit._local.clear()


@pytest.fixture
def outbox(monkeypatch):
    """SMTP configured, with the transport replaced by a list we can read."""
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
    assert found, f"no 6-digit code in the email:\n{body}"
    return found.group(1)


async def register_patient(c, email: str, password: str = PATIENT_PW):
    return await c.post(
        "/api/auth/patient/register",
        json={"full_name": "Asha Rao", "email": email, "password": password},
    )


async def user_by_email(email: str) -> User | None:
    async with SessionLocal() as db:
        return await db.scalar(select(User).where(func.lower(User.email) == email.lower()))


# ---------------------------------------------------------------- sign-up


class TestPatientSignUp:
    @pytest.mark.critical
    async def test_nothing_exists_until_the_code_is_entered(self, client, outbox):
        r = await register_patient(client, "asha@example.com")
        assert r.status_code == 202, r.text
        body = r.json()
        assert body["verification_required"] is True and body["sent_to"] == "a***a@example.com"
        assert "dev_code" not in body, "a real environment must never echo the code"
        assert not client.cookies.get("dc_patient"), "no session before the code"
        assert await user_by_email("asha@example.com") is None, "no account before the code"

        assert len(outbox) == 1
        msg = outbox[0]
        assert msg["To"] == "asha@example.com"
        assert msg["From"] == "NuvaLyf <no-reply@nuvalyf.test>"
        assert "verification code" in msg["Subject"].lower()

        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": body["verification_token"], "code": code_in(msg)},
        )
        assert r.status_code == 200, r.text
        assert r.json()["user"]["email_verified"] is True
        assert client.cookies.get("dc_patient"), "the code is what opens the session"
        assert (await client.get("/api/auth/patient/me")).status_code == 200

        user = await user_by_email("asha@example.com")
        assert user and user.role == Role.patient and user.email_verified_at is not None
        async with SessionLocal() as db:
            assert await db.scalar(select(PatientProfile.id).where(PatientProfile.user_id == user.id))
            assert await db.scalar(select(func.count(Consent.id)).where(Consent.user_id == user.id)) == 2
            assert await db.scalar(
                select(OutboxEvent.id).where(
                    OutboxEvent.event_type == "patient.created", OutboxEvent.aggregate_id == user.id
                )
            )
            row = await db.scalar(select(EmailCode).where(EmailCode.email == "asha@example.com"))
            assert row.consumed_at is not None and row.payload is None, "the password hash is not kept"

    async def test_the_password_chosen_at_sign_up_works_afterwards_without_a_code(self, client, outbox):
        r = await register_patient(client, "ravi@example.com")
        await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": r.json()["verification_token"], "code": code_in(outbox[0])},
        )
        client.cookies.clear()
        r = await client.post(
            "/api/auth/patient/login", json={"email": "ravi@example.com", "password": PATIENT_PW}
        )
        assert r.status_code == 200 and "user" in r.json(), "verified once: the password alone now"
        assert len(outbox) == 1, "no second email"

    async def test_wrong_codes_are_counted_and_capped(self, client, outbox):
        token = (await register_patient(client, "meera@example.com")).json()["verification_token"]
        for left in (4, 3, 2, 1):
            r = await client.post(
                "/api/auth/patient/email-code/verify", json={"verification_token": token, "code": "000000"}
            )
            assert r.status_code == 401 and f"{left} tr" in r.json()["detail"], r.text
        r = await client.post(
            "/api/auth/patient/email-code/verify", json={"verification_token": token, "code": "000000"}
        )
        assert r.status_code == 401 and "Ask for a new one" in r.json()["detail"]
        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": token, "code": code_in(outbox[0])},
        )
        assert r.status_code == 429, "after five wrong tries even the right code needs a fresh one"
        assert await user_by_email("meera@example.com") is None

    async def test_an_expired_code_is_refused(self, client, outbox):
        token = (await register_patient(client, "kiran@example.com")).json()["verification_token"]
        async with SessionLocal() as db:
            await db.execute(
                update(EmailCode)
                .where(EmailCode.email == "kiran@example.com")
                .values(expires_at=now_local() - timedelta(seconds=1))
            )
            await db.commit()
        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": token, "code": code_in(outbox[0])},
        )
        assert r.status_code == 410

    async def test_a_new_code_replaces_the_old_one(self, client, outbox):
        token = (await register_patient(client, "dev@example.com")).json()["verification_token"]
        first = code_in(outbox[0])
        r = await client.post("/api/auth/patient/email-code/resend", json={"verification_token": token})
        assert r.status_code == 429 and "wait" in r.json()["detail"], "a new code at most once a minute"

        async with SessionLocal() as db:
            await db.execute(
                update(EmailCode)
                .where(EmailCode.email == "dev@example.com")
                .values(last_sent_at=now_local() - timedelta(minutes=2))
            )
            await db.commit()
        r = await client.post("/api/auth/patient/email-code/resend", json={"verification_token": token})
        assert r.status_code == 200 and len(outbox) == 2
        second = code_in(outbox[1])
        if first != second:  # one-in-a-million that they coincide
            r = await client.post(
                "/api/auth/patient/email-code/verify", json={"verification_token": token, "code": first}
            )
            assert r.status_code == 401, "the old code must stop working"
        r = await client.post(
            "/api/auth/patient/email-code/verify", json={"verification_token": token, "code": second}
        )
        assert r.status_code == 200

    async def test_an_address_gets_at_most_five_emails_an_hour(self, client, outbox):
        for _ in range(email_codes.MAX_SENDS_PER_HOUR):
            assert (await register_patient(client, "flood@example.com")).status_code == 202
        r = await register_patient(client, "flood@example.com")
        assert r.status_code == 429 and len(outbox) == email_codes.MAX_SENDS_PER_HOUR

    async def test_an_existing_address_is_refused(self, client, outbox):
        r = await register_patient(client, "patient@docconnect.dev")
        assert r.status_code == 409 and outbox == []


class TestCodeBinding:
    @pytest.mark.critical
    async def test_a_code_only_finishes_the_sign_up_it_was_sent_for(self, client, outbox):
        """The takeover this design rules out: someone registers YOUR address with THEIR
        password. Each sign-up has its own token, so your code cannot finish theirs, and
        the account that comes into being carries the password you chose."""
        victim = (await register_patient(client, "target@example.com", "Victim-Passw0rd!x1")).json()
        attacker = (await register_patient(client, "target@example.com", "Attacker-Passw0rd!x2")).json()
        victims_code = code_in(outbox[0])

        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": attacker["verification_token"], "code": victims_code},
        )
        assert r.status_code == 401, "the victim's code must not finish the attacker's sign-up"

        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": victim["verification_token"], "code": victims_code},
        )
        assert r.status_code == 200
        client.cookies.clear()
        ok = await client.post(
            "/api/auth/patient/login", json={"email": "target@example.com", "password": "Victim-Passw0rd!x1"}
        )
        bad = await client.post(
            "/api/auth/patient/login",
            json={"email": "target@example.com", "password": "Attacker-Passw0rd!x2"},
        )
        assert ok.status_code == 200 and bad.status_code == 401

    async def test_a_patient_token_does_not_work_on_the_doctor_portal(self, client, outbox):
        token = (await register_patient(client, "cross@example.com")).json()["verification_token"]
        r = await client.post(
            "/api/auth/doctor/email-code/verify",
            json={"verification_token": token, "code": code_in(outbox[0])},
        )
        assert r.status_code == 400 and await user_by_email("cross@example.com") is None

    async def test_a_finished_verification_cannot_be_replayed(self, client, outbox):
        token = (await register_patient(client, "once@example.com")).json()["verification_token"]
        code = code_in(outbox[0])
        assert (
            await client.post(
                "/api/auth/patient/email-code/verify", json={"verification_token": token, "code": code}
            )
        ).status_code == 200
        r = await client.post(
            "/api/auth/patient/email-code/verify", json={"verification_token": token, "code": code}
        )
        assert r.status_code == 400


# ---------------------------------------------------------------- older accounts at sign-in


class TestUnverifiedSignIn:
    @pytest.mark.critical
    async def test_an_unverified_account_gets_a_code_not_a_session(self, client, outbox):
        async with SessionLocal() as db:
            await db.execute(
                update(User).where(User.email == "patient@docconnect.dev").values(email_verified_at=None)
            )
            await db.commit()

        r = await client.post(
            "/api/auth/patient/login", json={"email": "patient@docconnect.dev", "password": DEMO_PASSWORD}
        )
        assert r.status_code == 200 and r.json()["verification_required"] is True
        assert "user" not in r.json() and not client.cookies.get("dc_patient")
        assert len(outbox) == 1 and outbox[0]["To"] == "patient@docconnect.dev"

        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": r.json()["verification_token"], "code": code_in(outbox[0])},
        )
        assert r.status_code == 200 and client.cookies.get("dc_patient")
        assert (await user_by_email("patient@docconnect.dev")).email_verified_at is not None

        client.cookies.clear()
        r = await client.post(
            "/api/auth/patient/login", json={"email": "patient@docconnect.dev", "password": DEMO_PASSWORD}
        )
        assert "user" in r.json() and len(outbox) == 1, "once verified, no more codes"

    async def test_an_authenticator_does_not_route_around_the_email_check(self, client, outbox):
        """/login/mfa starts a session without looking at the email, so the email check
        must come first. Only administrators can enrol today, but an administrator
        re-roled to doctor keeps the authenticator."""
        async with SessionLocal() as db:
            await db.execute(
                update(User)
                .where(User.email == "doctor@docconnect.dev")
                .values(email_verified_at=None, totp_secret="JBSWY3DPEHPK3PXP", totp_enabled_at=now_local())
            )
            await db.commit()
        r = await client.post(
            "/api/auth/doctor/login", json={"email": "doctor@docconnect.dev", "password": DEMO_PASSWORD}
        )
        assert r.status_code == 200, r.text
        assert r.json().get("verification_required") is True and "mfa_token" not in r.json()

    async def test_a_wrong_password_never_sends_a_code(self, client, outbox):
        async with SessionLocal() as db:
            await db.execute(
                update(User).where(User.email == "patient@docconnect.dev").values(email_verified_at=None)
            )
            await db.commit()
        r = await client.post(
            "/api/auth/patient/login", json={"email": "patient@docconnect.dev", "password": "wrong-one"}
        )
        assert r.status_code == 401 and outbox == []

    @pytest.mark.critical
    async def test_administrators_are_not_asked_for_an_email_code(self, client, outbox):
        async with SessionLocal() as db:
            await db.execute(
                update(User).where(User.email == "admin@docconnect.dev").values(email_verified_at=None)
            )
            await db.commit()
        r = await client.post(
            "/api/auth/admin/login", json={"email": "admin@docconnect.dev", "password": DEMO_PASSWORD}
        )
        assert r.status_code == 200 and "user" in r.json() and outbox == []

    async def test_the_seed_vouches_for_its_demo_accounts(self, client):
        for email in ("patient@docconnect.dev", "doctor@docconnect.dev"):
            assert (await user_by_email(email)).email_verified_at is not None


# ---------------------------------------------------------------- doctors


class TestDoctorSignUp:
    @pytest.mark.critical
    async def test_join_then_onboarding(self, client, outbox):
        r = await client.post(
            "/api/auth/doctor/join",
            json={"full_name": "Kavya Iyer", "email": "kavya@example.com", "password": DOCTOR_PW},
        )
        assert r.status_code == 202, r.text
        assert await user_by_email("kavya@example.com") is None

        r = await client.post(
            "/api/auth/doctor/email-code/verify",
            json={"verification_token": r.json()["verification_token"], "code": code_in(outbox[0])},
        )
        assert r.status_code == 200, r.text
        assert r.json()["next"] == "/doctor/onboarding"
        assert client.cookies.get("dc_doctor")
        user = await user_by_email("kavya@example.com")
        assert user.role == Role.doctor and user.email_verified_at is not None
        async with SessionLocal() as db:
            assert await db.scalar(select(Doctor.id).where(Doctor.user_id == user.id)) is None, (
                "the profile is onboarding's job, as with the mobile join"
            )

    async def test_join_respects_invite_only(self, client, outbox, monkeypatch):
        monkeypatch.setattr(get_settings(), "enabled_features", "waitlist")
        r = await client.post(
            "/api/auth/doctor/join",
            json={"full_name": "Kavya Iyer", "email": "invite@example.com", "password": DOCTOR_PW},
        )
        assert r.status_code == 403 and outbox == []

    async def test_doctors_get_the_staff_password_rule(self, client, outbox):
        r = await client.post(
            "/api/auth/doctor/join",
            json={"full_name": "Kavya Iyer", "email": "weak@example.com", "password": "short1A!"},
        )
        assert r.status_code == 422 and outbox == []

    async def test_a_full_application_creates_the_profile_on_verify(self, client, outbox):
        async with SessionLocal() as db:
            specialty = await db.scalar(select(Specialty.id).limit(1))
        r = await client.post(
            "/api/auth/doctor/register",
            json={
                "full_name": "Arjun Mehta",
                "email": "arjun@example.com",
                "password": DOCTOR_PW,
                "specialty_id": specialty,
                "registration_no": "KMC-55501",
            },
        )
        assert r.status_code == 202, r.text
        r = await client.post(
            "/api/auth/doctor/email-code/verify",
            json={"verification_token": r.json()["verification_token"], "code": code_in(outbox[0])},
        )
        assert r.status_code == 200
        user = await user_by_email("arjun@example.com")
        async with SessionLocal() as db:
            doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        assert (
            doctor and doctor.registration_no == "KMC-55501" and doctor.verification_status.value == "pending"
        )

    async def test_changing_email_in_onboarding_needs_proving_again(self, client, outbox):
        from app.services import verification as v

        r = await client.post(
            "/api/auth/doctor/join",
            json={"full_name": "Kavya Iyer", "email": "kavya.old@example.com", "password": DOCTOR_PW},
        )
        r = await client.post(
            "/api/auth/doctor/email-code/verify",
            json={"verification_token": r.json()["verification_token"], "code": code_in(outbox[0])},
        )
        assert r.status_code == 200
        async with SessionLocal() as db:
            specialty = await db.scalar(select(Specialty.id).limit(1))
        r = await client.put(
            "/api/doctor/onboarding/identity",
            json={
                "full_name": "Kavya Rao",
                "email": "kavya.new@example.com",
                "system_of_medicine": "allopathy",
                "specialty_id": specialty,
                "title": "MBBS, MD",
                "registration_no": "TEST-REG-77123",
                "council": v.councils("allopathy")[0],
            },
        )
        assert r.status_code == 200, r.text
        user = await user_by_email("kavya.new@example.com")
        assert user.email_verified_at is None, "a new address is an unproved address"


# ---------------------------------------------------------------- mobile codes are off


class TestMobileCodesAreOff:
    @pytest.mark.critical
    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("/api/auth/patient/otp/request", {"phone": "9876543210"}),
            ("/api/auth/patient/otp/verify", {"phone": "9876543210", "code": "123456"}),
            ("/api/auth/doctor/otp/request", {"phone": "9876543210"}),
            ("/api/auth/doctor/otp/verify", {"phone": "9876543210", "code": "123456"}),
        ],
    )
    async def test_mobile_sign_in_is_refused(self, client, path, body):
        """No text was ever sent, and these routes create accounts with no email at all."""
        assert (await client.post(path, json=body)).status_code == 503

    async def test_production_refuses_the_sms_flag(self):
        problems = collect_problems(Settings(environment="production", enabled_features="waitlist,sms"))
        assert any("sms is in ENABLED_FEATURES" in p for p in problems)


# ---------------------------------------------------------------- when sending fails


class TestDelivery:
    async def test_a_failed_send_stores_nothing_and_says_so(self, client, monkeypatch):
        def refuse(_s, _msg):
            raise mailer.MailFailed("smtp.test refused the sign-in (535)")

        monkeypatch.setattr(mailer, "_deliver", refuse)
        r = await register_patient(client, "fail@example.com")
        assert r.status_code == 503 and "couldn't send" in r.json()["detail"]
        async with SessionLocal() as db:
            assert await db.scalar(select(EmailCode.id).where(EmailCode.email == "fail@example.com")) is None

    async def test_a_real_environment_without_smtp_explains_itself(self, client, monkeypatch):
        monkeypatch.setattr(get_settings(), "smtp_host", "")
        monkeypatch.setattr(get_settings(), "otp_dev_echo", False)
        r = await register_patient(client, "nosmtp@example.com")
        assert r.status_code == 503 and "isn't set up" in r.json()["detail"]

    async def test_development_shows_the_code_when_smtp_is_missing(self, client, monkeypatch):
        monkeypatch.setattr(get_settings(), "smtp_host", "")
        monkeypatch.setattr(get_settings(), "otp_dev_echo", True)
        r = await register_patient(client, "local@example.com")
        assert r.status_code == 202 and re.fullmatch(r"\d{6}", r.json()["dev_code"])
        r = await client.post(
            "/api/auth/patient/email-code/verify",
            json={"verification_token": r.json()["verification_token"], "code": r.json()["dev_code"]},
        )
        assert r.status_code == 200

    async def test_codes_older_than_a_day_are_purged(self, client, outbox):
        await register_patient(client, "old@example.com")
        async with SessionLocal() as db:
            await db.execute(
                update(EmailCode)
                .where(EmailCode.email == "old@example.com")
                .values(created_at=now_local() - timedelta(days=2))
            )
            await db.commit()
            assert await email_codes.purge_old(db) == 1
            await db.commit()
            assert await db.scalar(select(EmailCode.id).where(EmailCode.email == "old@example.com")) is None


# ---------------------------------------------------------------- the SMTP transport


class _FakeSMTP:
    """Records what mailer._deliver asks of a server."""

    made: ClassVar[list] = []

    def __init__(self, host, port, timeout=None, context=None):
        self.args = (host, port)
        self.calls: list = []
        self.offers_starttls = True
        _FakeSMTP.made.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def ehlo(self):
        self.calls.append("ehlo")

    def has_extn(self, name):
        return self.offers_starttls and name == "starttls"

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, _password):
        self.calls.append(("login", user))

    def send_message(self, msg):
        self.calls.append(("send", msg["To"]))


class TestTransport:
    def _settings(self, **kw) -> Settings:
        base = {
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 465,
            "smtp_secure": True,
            "smtp_user": "me@gmail.com",
            "smtp_password": "app-password",
            "smtp_from": "NuvaLyf <me@gmail.com>",
        }
        return Settings(**{**base, **kw})

    async def test_port_465_speaks_tls_from_the_first_byte(self, monkeypatch):
        _FakeSMTP.made = []
        monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", _FakeSMTP)
        s = self._settings()
        mailer._deliver(s, mailer.build(s, "a@example.com", "s", "t"))
        server = _FakeSMTP.made[0]
        assert server.args == ("smtp.gmail.com", 465)
        assert server.calls == [("login", "me@gmail.com"), ("send", "a@example.com")]

    async def test_port_587_upgrades_with_starttls_before_signing_in(self, monkeypatch):
        _FakeSMTP.made = []
        monkeypatch.setattr(mailer.smtplib, "SMTP", _FakeSMTP)
        s = self._settings(smtp_port=587, smtp_secure=False)
        mailer._deliver(s, mailer.build(s, "a@example.com", "s", "t"))
        calls = _FakeSMTP.made[0].calls
        assert calls.index("starttls") < calls.index(("login", "me@gmail.com")), "never sign in unencrypted"

    async def test_a_server_without_starttls_is_refused(self, monkeypatch):
        class NoTLS(_FakeSMTP):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self.offers_starttls = False

        monkeypatch.setattr(mailer.smtplib, "SMTP", NoTLS)
        s = self._settings(smtp_port=587, smtp_secure=False)
        with pytest.raises(mailer.MailFailed, match="unencrypted"):
            mailer._deliver(s, mailer.build(s, "a@example.com", "s", "t"))

    async def test_a_refused_sign_in_says_why_without_the_password(self, monkeypatch):
        class Refuses(_FakeSMTP):
            def login(self, user, _password):
                raise smtplib.SMTPAuthenticationError(534, b"5.7.9 Application-specific password required.")

        monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", Refuses)
        s = self._settings(smtp_password="super-secret-value")
        with pytest.raises(mailer.MailFailed) as e:
            mailer._deliver(s, mailer.build(s, "a@example.com", "s", "t"))
        assert "Application-specific password required" in str(e.value)
        assert "super-secret-value" not in str(e.value)

    async def test_message_ids_use_the_senders_domain(self):
        s = self._settings()
        msg = mailer.build(s, "a@example.com", "s", "t", "<p>t</p>")
        assert msg["Message-ID"].endswith("@gmail.com>")
        assert msg.get_body(preferencelist=("html",)) is not None
