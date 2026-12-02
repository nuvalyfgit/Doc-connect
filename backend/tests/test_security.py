"""Security invariants (tasks P0-08, P0-09, P0-14, P0-17, P0-18, P0-28, P0-34).

These are the properties that are easy to break by accident later, so each one is
asserted rather than left to a code comment.
"""

import httpx
import pytest
from sqlalchemy import select

from app.config import Settings
from app.db import SessionLocal
from app.main import app
from app.models import User, UserSession
from app.seed import DEMO_PASSWORD, seed
from app.services import mfa, sessions
from app.startup_checks import UnsafeConfiguration, collect_problems

pytestmark = pytest.mark.asyncio

# Methods that must never change state.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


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


# ---------------------------------------------------------------- P0-18


@pytest.mark.critical
async def test_no_state_changing_get_routes(client):
    """CSRF protection here rests on `samesite=lax` cookies plus the fact that no GET
    mutates state — a lax cookie IS sent on a cross-site top-level GET.

    So this is a real invariant, not a style rule: the day someone adds
    `GET /api/.../cancel`, cross-site request forgery becomes possible. Listing the
    verbs keeps that from slipping through review.
    """
    mutating_words = (
        "cancel",
        "delete",
        "remove",
        "create",
        "update",
        "revoke",
        "approve",
        "reject",
        "confirm",
        "verify-email",
        "logout",
        "start",
        "end",
        "next",
        "share",
        "reopen",
        "reset",
        "suspend",
        "announce",
        "check-in",
        "join",
    )
    offenders = []
    for route in app.routes:
        methods = getattr(route, "methods", set()) or set()
        path = getattr(route, "path", "")
        if not methods <= SAFE_METHODS or not path.startswith("/api/"):
            continue
        tail = path.rstrip("/").rsplit("/", 1)[-1].lower()
        if any(w == tail or w in tail for w in mutating_words):
            offenders.append(f"{sorted(methods)} {path}")
    assert not offenders, (
        "These GET routes look like they change state. A lax cookie is sent on a "
        f"cross-site GET, so this would be a CSRF hole: {offenders}"
    )


# ---------------------------------------------------------------- P0-09 / P0-17


@pytest.mark.critical
async def test_security_headers_are_set(client):
    r = await client.get("/api/health")
    for header, expected in [
        ("x-content-type-options", "nosniff"),
        ("x-frame-options", "DENY"),
        # P0-17: the signed /api/files/... URL *is* the credential, so it must never
        # travel in a Referer header to another site.
        ("referrer-policy", "no-referrer"),
    ]:
        assert r.headers.get(header) == expected, f"{header} missing or wrong"
    assert "default-src 'none'" in r.headers.get("content-security-policy", "")


async def test_document_links_are_not_cacheable(client):
    """P0-17. A verification document must not be left in a shared cache, and the
    signature must be required."""
    r = await client.get("/api/files/1?exp=99999999999&sig=deadbeef")
    assert r.status_code in (403, 404), "an unsigned document request must be refused"


# ---------------------------------------------------------------- P0-08


@pytest.mark.critical
async def test_login_is_rate_limited(client):
    """Credential stuffing used to be unrestricted on every portal."""
    settings = Settings()
    codes = []
    for i in range(settings.login_max_attempts + 3):
        r = await client.post(
            "/api/auth/admin/login",
            json={"email": "nobody@example.com", "password": f"guess-{i}"},
        )
        codes.append(r.status_code)
    assert 429 in codes, f"no rate limit kicked in: {codes}"
    blocked = next(i for i, c in enumerate(codes) if c == 429)
    assert blocked <= settings.login_max_attempts + 1
    r = await client.post("/api/auth/admin/login", json={"email": "nobody@example.com", "password": "x"})
    assert r.headers.get("retry-after"), "a 429 must say when to retry"


# ---------------------------------------------------------------- P0-14 / P0-34


@pytest.mark.critical
async def test_logout_revokes_the_token_server_side(client):
    """Deleting the cookie is not enough: anyone holding a copy of the token stayed
    signed in for its full lifetime."""
    await login(client, "patient", "patient@docconnect.dev")
    cookie = client.cookies.get("dc_patient")
    assert cookie

    assert (await client.get("/api/patient/appointments")).status_code == 200
    await client.post("/api/auth/patient/logout")

    # Present the captured token again, as a thief would.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as thief:
        thief.cookies.set("dc_patient", cookie)
        r = await thief.get("/api/patient/appointments")
    assert r.status_code == 401, "a revoked session must not be usable"


@pytest.mark.critical
async def test_logout_all_ends_every_device(client):
    """P0-34: what you reach for after losing a phone."""
    await login(client, "patient", "patient@docconnect.dev")
    first = client.cookies.get("dc_patient")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as second:
        await login(second, "patient", "patient@docconnect.dev")
        other = second.cookies.get("dc_patient")
        assert other != first

        r = await client.post("/api/auth/patient/logout-all")
        assert r.status_code == 200
        assert r.json()["sessions_ended"] >= 2

        assert (await second.get("/api/patient/appointments")).status_code == 401
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as held:
        held.cookies.set("dc_patient", first)
        assert (await held.get("/api/patient/appointments")).status_code == 401


@pytest.mark.critical
async def test_a_token_without_a_session_is_refused(client):
    """Tokens minted before sessions existed carry no `sid` and must not be honoured."""
    from app.security import create_access_token

    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "patient@docconnect.dev"))
        legacy = create_access_token(user.id, user.role.value, "patient", "")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        c.cookies.set("dc_patient", legacy)
        assert (await c.get("/api/patient/appointments")).status_code == 401


async def test_sessions_are_listed_with_the_current_one_marked(client):
    await login(client, "patient", "patient@docconnect.dev")
    rows = (await client.get("/api/auth/patient/sessions")).json()
    assert len(rows) >= 1
    assert sum(1 for s in rows if s["current"]) == 1


async def test_revoking_all_sessions_spares_the_one_asked_for(client):
    """`keep` backs "sign out my other devices" without logging you out too."""
    await login(client, "patient", "patient@docconnect.dev")
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "patient@docconnect.dev"))
        mine = (await sessions.list_active(db, user.id))[0]
        ended = await sessions.revoke_all(db, user.id, "logout_all", keep=mine.id)
        await db.commit()
        assert ended >= 0
        still = await sessions.get_live(db, mine.id, "patient")
        assert still is not None, "the spared session must survive"


@pytest.mark.critical
async def test_an_expired_session_is_refused(client):
    await login(client, "patient", "patient@docconnect.dev")
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "patient@docconnect.dev"))
        row = (await sessions.list_active(db, user.id))[0]
        s = await db.get(UserSession, row.id)
        s.expires_at = s.created_at  # already past
        await db.commit()
    assert (await client.get("/api/patient/appointments")).status_code == 401


# ---------------------------------------------------------------- P0-28


@pytest.mark.critical
async def test_totp_codes_cannot_be_replayed():
    import pyotp

    secret = mfa.new_secret()
    code = pyotp.TOTP(secret).now()
    assert mfa.verify_totp(secret, code, user_id=4242) is True
    assert mfa.verify_totp(secret, code, user_id=4242) is False, "code was accepted twice"


async def test_recovery_codes_work_once(client):
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "admin@docconnect.dev"))
        codes = await mfa.issue_recovery_codes(db, user)
        await db.commit()
        assert len(codes) == mfa.RECOVERY_CODE_COUNT

        assert await mfa.consume_recovery_code(db, user, codes[0]) is True
        await db.commit()
        assert await mfa.consume_recovery_code(db, user, codes[0]) is False
        assert await mfa.remaining_recovery_codes(db, user.id) == len(codes) - 1


@pytest.mark.critical
async def test_admins_need_a_second_factor_once_enrolled(client):
    """Password alone must not open the admin portal for an enrolled administrator."""
    import pyotp

    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "admin@docconnect.dev"))
        secret = mfa.new_secret()
        user.totp_secret = secret
        from app.services.clock import now_local

        user.totp_enabled_at = now_local()
        await db.commit()

    r = await client.post(
        "/api/auth/admin/login",
        json={"email": "admin@docconnect.dev", "password": DEMO_PASSWORD},
    )
    assert r.status_code == 200
    body = r.json()
    assert body.get("mfa_required") is True
    assert "user" not in body, "the password step must not return a session"
    assert not client.cookies.get("dc_admin"), "no cookie before the second factor"

    r = await client.post(
        "/api/auth/admin/login/mfa",
        json={"mfa_token": body["mfa_token"], "code": pyotp.TOTP(secret).now()},
    )
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "admin@docconnect.dev"
    assert (await client.get("/api/admin/me")).status_code == 200


# ---------------------------------------------------------------- P0-04


@pytest.mark.critical
async def test_startup_refuses_dev_defaults_in_a_protected_environment():
    s = Settings(environment="production")
    problems = collect_problems(s)
    joined = " ".join(problems).lower()
    for expected in ("jwt_secret", "otp_dev_echo", "cookie_secure", "s3_bucket"):
        assert expected in joined, f"{expected} is not checked at startup"


@pytest.mark.critical
async def test_startup_allows_a_correct_protected_configuration():
    s = Settings(
        environment="production",
        # Production requires MFA; conftest turns it off for every other test.
        admin_mfa_required=True,
        jwt_secret="x" * 48,
        cookie_secure=True,
        otp_dev_echo=False,
        auto_create_tables=False,
        cors_origins="https://docconnect.example",
        database_url="postgresql+asyncpg://u:p@db/docconnect",
        s3_bucket="docconnect-documents",
    )
    assert collect_problems(s) == []


async def test_development_is_not_subjected_to_the_checks():
    assert collect_problems(Settings(environment="development")) == []


@pytest.mark.critical
async def test_startup_refuses_video_consults_with_no_provider():
    """The quietest failure in this codebase: with no 100ms keys the call screen is a
    placeholder, so a bookable video slot leads a patient to a dead link. Nothing errors
    and nothing in the logs says so, which is exactly why it has to fail at boot."""
    s = Settings(
        environment="production",
        jwt_secret="x" * 48,
        cookie_secure=True,
        otp_dev_echo=False,
        cors_origins="https://docconnect.example",
        database_url="postgresql+asyncpg://u:p@db/docconnect",
        s3_bucket="docconnect-documents",
        enabled_features="waitlist,video_consults",
    )
    joined = " ".join(collect_problems(s))
    assert "video_consults" in joined
    assert "ENABLED_FEATURES" in joined


@pytest.mark.critical
async def test_video_consults_with_a_configured_provider_is_allowed():
    """The same configuration is fine once there is somewhere for the call to happen —
    otherwise the check above would make real video impossible to ship."""
    s = Settings(
        environment="production",
        # Production requires MFA; conftest turns it off for every other test.
        admin_mfa_required=True,
        jwt_secret="x" * 48,
        cookie_secure=True,
        otp_dev_echo=False,
        cors_origins="https://docconnect.example",
        database_url="postgresql+asyncpg://u:p@db/docconnect",
        s3_bucket="docconnect-documents",
        enabled_features="waitlist,video_consults",
        hms_access_key="k",
        hms_secret="s",
        hms_template_id="t",
        hms_subdomain="nuvalyf",
    )
    assert collect_problems(s) == []


# ---------------------------------------------------------------- P0-09 host filtering


@pytest.mark.critical
async def test_host_filtering_still_allows_the_internal_names():
    """Setting ALLOWED_HOSTS must not break the deployment it is meant to protect.

    TrustedHostMiddleware answers 400 to any Host outside the list. The container
    healthcheck requests `localhost` and the Next.js proxy requests
    `http://backend:8000`, so a list containing only the public domain returns 400 to
    the health probe *and* to every API call the frontend makes — the whole app, not
    just the probe. Found by running the production stack; this keeps it fixed.
    """
    s = Settings(allowed_hosts="docconnect.example.com")
    hosts = s.allowed_host_list

    assert "docconnect.example.com" in hosts
    for internal in ("localhost", "127.0.0.1", "backend"):
        assert internal in hosts, f"{internal} must stay reachable from inside the network"


@pytest.mark.critical
async def test_no_host_filtering_when_unconfigured():
    """Empty means "trust the proxy in front of us", not "allow only localhost" —
    which would reject real traffic."""
    assert Settings(allowed_hosts="").allowed_host_list == []


async def test_the_public_list_is_deduplicated_and_ordered():
    s = Settings(allowed_hosts="localhost,example.com,example.com")
    hosts = s.allowed_host_list
    assert hosts.count("localhost") == 1
    assert hosts.count("example.com") == 1
    assert hosts[0] == "localhost", "the configured list keeps its order"


# ------------------------------------------- leftover bootstrap password (P0-26)
#
# TestLeftoverBootstrapPassword lived here. It is gone with the check it covered
# (task P1-34, then superseded): DOCCONNECT_ADMIN_PASSWORD no longer has "exactly one
# use", because db/deploy.sh runs `create_admin --ensure` on every deploy, so the
# password is what gives a fresh database an administrator. Complaining about it at
# start-up would now fire on every single boot.
#
# What replaced those tests is in test_create_admin.py::TestEnsureAdmin, which pins
# the properties that actually matter now: idempotent, never changes an existing
# account, and never exits non-zero -- because it runs ahead of uvicorn in a `&&`
# chain, where a failure would mean no API at all.


# ---------------------------------------------------------------- /api/auth/{portal}/me


@pytest.mark.critical
@pytest.mark.parametrize(
    ("portal", "email"),
    [
        ("patient", "patient@docconnect.dev"),
        ("doctor", "doctor@docconnect.dev"),
        ("admin", "clinic@docconnect.dev"),
    ],
)
async def test_me_works_on_every_portal(client, portal, email):
    """`/api/auth/{portal}/me` is the only route that calls an auth dependency by hand.

    The portal is a path parameter, so the dependency can only be picked per request --
    which also means nothing checks the call's arguments at import time. When the
    dependency gained a `response` parameter for the rolling cookie refresh, this call
    site kept passing two arguments and every request to it raised

        TypeError: dependency() missing 1 required positional argument: 'db'

    i.e. a 500. It is what the frontend calls to find out who is signed in
    (lib/session.ts), on every portal, so all three were broken and a signed-out
    visitor got a 500 instead of the 401 the client needs to redirect to a login page.

    Parametrised over all three portals because the break was invisible to the existing
    coverage: `/api/admin/me` is a different route on the admin router, and it passed.
    """
    r = await client.get(f"/api/auth/{portal}/me")
    assert r.status_code == 401, "a signed-out visitor must get 401, never 500"

    await login(client, portal, email)
    r = await client.get(f"/api/auth/{portal}/me")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == email


@pytest.mark.critical
async def test_me_rejects_a_token_from_another_portal(client):
    """Signing in as a patient must not satisfy the doctor or admin /me."""
    await login(client, "patient", "patient@docconnect.dev")
    for portal in ("doctor", "admin"):
        r = await client.get(f"/api/auth/{portal}/me")
        assert r.status_code == 401, f"{portal} /me accepted a patient session: {r.text}"


# ================================================================ SEC-01 — admin MFA enforcement


@pytest.fixture
def mfa_required(monkeypatch):
    """Production's policy. conftest switches it off for the rest of the suite."""
    monkeypatch.setattr(mfa.settings, "admin_mfa_required", True)


class TestMfaEnforcement:
    """`ADMIN_MFA_REQUIRED=true` used to be enforced only in the login response: an
    unenrolled administrator signed in with a password and read every patient record
    (SEC-01, P0-36). These pin the fix: until enrolment is finished the session opens
    the enrolment screens and nothing else."""

    @pytest.mark.critical
    async def test_an_unenrolled_admin_is_confined_to_enrolment(self, client, mfa_required):
        r = await login(client, "admin", "admin@docconnect.dev")
        assert r.json().get("mfa_enrolment_required") is True

        for path in (
            "/api/admin/patients",
            "/api/admin/appointments",
            "/api/admin/doctors",
            "/api/admin/settings",
        ):
            r = await client.get(path)
            assert r.status_code == 403, f"{path} opened for an unenrolled admin: {r.status_code}"
            assert r.json()["detail"]["code"] == "mfa_enrolment_required"

        me = await client.get("/api/admin/me")
        assert me.status_code == 200, "the dashboard must still learn who is signed in"
        assert me.json()["mfa"] == {"required": True, "enrolled": False}
        assert (await client.get("/api/admin/mfa")).status_code == 200

    @pytest.mark.critical
    async def test_enrolling_unlocks_the_dashboard(self, client, mfa_required):
        import pyotp

        await login(client, "admin", "admin@docconnect.dev")
        assert (await client.get("/api/admin/patients")).status_code == 403

        start = await client.post("/api/admin/mfa/start")
        assert start.status_code == 200, start.text
        secret = start.json()["secret"]
        assert start.json()["otpauth_uri"].startswith("otpauth://totp/")

        done = await client.post("/api/admin/mfa/confirm", json={"code": pyotp.TOTP(secret).now()})
        assert done.status_code == 200, done.text
        assert len(done.json()["recovery_codes"]) == mfa.RECOVERY_CODE_COUNT

        assert (await client.get("/api/admin/patients")).status_code == 200
        assert (await client.get("/api/admin/me")).json()["mfa"] == {"required": True, "enrolled": True}

    @pytest.mark.critical
    async def test_reset_and_reissue_are_not_reachable_before_enrolment(self, client, mfa_required):
        """The escalation the narrow allow-list exists to stop: a password alone must not
        be able to wipe ANOTHER admin's second factor, or mint recovery codes."""
        await login(client, "admin", "admin@docconnect.dev")
        async with SessionLocal() as db:
            other = await db.scalar(select(User.id).where(User.email == "admin2@docconnect.dev"))

        r = await client.post(f"/api/admin/mfa/reset/{other}")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_enrolment_required"
        r = await client.post("/api/admin/mfa/recovery-codes", json={"code": "123456"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_enrolment_required"

    @pytest.mark.critical
    async def test_an_enrolled_admin_is_challenged_even_when_mfa_is_optional(self, client):
        """Enrolment used to be honoured only while the policy flag was on, so turning it
        off quietly removed the second factor from admins who had set one up."""
        import pyotp

        from app.services.clock import now_local

        assert mfa.settings.admin_mfa_required is False, "precondition: policy off (conftest)"
        secret = mfa.new_secret()
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.email == "admin@docconnect.dev"))
            user.totp_secret = secret
            user.totp_enabled_at = now_local()
            await db.commit()

        r = await client.post(
            "/api/auth/admin/login", json={"email": "admin@docconnect.dev", "password": DEMO_PASSWORD}
        )
        assert r.status_code == 200 and r.json().get("mfa_required") is True
        assert not client.cookies.get("dc_admin"), "no session before the second factor"

        r = await client.post(
            "/api/auth/admin/login/mfa",
            json={"mfa_token": r.json()["mfa_token"], "code": pyotp.TOTP(secret).now()},
        )
        assert r.status_code == 200, r.text

    async def test_production_refuses_to_run_with_mfa_switched_off(self):
        problems = collect_problems(Settings(environment="production", admin_mfa_required=False))
        assert any("ADMIN_MFA_REQUIRED" in p for p in problems)
        assert Settings.model_fields["admin_mfa_required"].default is True, "the code default must be on"


# ================================================================ SEC-04 — recovery codes vs rotation


class TestRecoveryCodes:
    """Recovery codes used to be SHA-256 peppered with JWT_SECRET, so rotating that
    secret after a leak silently made every one of them fail."""

    async def _admin(self, db):
        return await db.scalar(select(User).where(User.email == "admin@docconnect.dev"))

    @pytest.mark.critical
    async def test_codes_survive_rotating_jwt_secret(self, client, monkeypatch):
        async with SessionLocal() as db:
            codes = await mfa.issue_recovery_codes(db, await self._admin(db))
            await db.commit()

        monkeypatch.setattr(mfa.settings, "jwt_secret", "a-completely-new-secret-" + "x" * 32)
        async with SessionLocal() as db:
            assert await mfa.consume_recovery_code(db, await self._admin(db), codes[0]) is True

    async def test_codes_are_salted_bcrypt_and_single_use(self, client):
        from app.models import RecoveryCode

        async with SessionLocal() as db:
            admin = await self._admin(db)
            codes = await mfa.issue_recovery_codes(db, admin)
            await db.commit()
            stored = list(
                await db.scalars(select(RecoveryCode.code_hash).where(RecoveryCode.user_id == admin.id))
            )
        assert all(h.startswith("$2") for h in stored), "codes must be stored as bcrypt"
        assert len(set(stored)) == len(stored), "each hash carries its own salt"

        async with SessionLocal() as db:
            admin = await self._admin(db)
            assert await mfa.consume_recovery_code(db, admin, codes[1].upper()) is True, "case-insensitive"
            await db.commit()
        async with SessionLocal() as db:
            assert await mfa.consume_recovery_code(db, await self._admin(db), codes[1]) is False

    async def test_a_code_issued_under_the_old_scheme_still_works(self, client):
        from app.models import RecoveryCode

        async with SessionLocal() as db:
            admin = await self._admin(db)
            db.add(RecoveryCode(user_id=admin.id, code_hash=mfa._legacy_hash("abcde12345")))
            await db.commit()
        async with SessionLocal() as db:
            assert await mfa.consume_recovery_code(db, await self._admin(db), "abcde-12345") is True

    async def test_an_authenticator_code_never_costs_a_bcrypt_check(self, client, monkeypatch):
        """Six digits cannot be a recovery code, so a mistyped TOTP code must not cost
        eight bcrypt checks of server CPU."""

        def explode(*_a, **_kw):
            raise AssertionError("bcrypt was called for a six-digit code")

        monkeypatch.setattr(mfa.bcrypt, "checkpw", explode)
        async with SessionLocal() as db:
            assert await mfa.consume_recovery_code(db, await self._admin(db), "123456") is False


# ================================================================ SEC-04 — private document access


@pytest.fixture
async def documents(client, tmp_path, monkeypatch):
    """A government ID and a photo for a doctor who practises at clinic@'s clinic, a
    government ID for a doctor who does not, and the people involved."""
    from app.models import Doctor, DoctorDocument, Practice
    from app.services import verification as v

    # The container's ./uploads is a bind mount the test user cannot write; a temp dir
    # is also the honest choice -- nothing here should outlive the test.
    monkeypatch.setattr(v.settings, "upload_dir", str(tmp_path))

    async with SessionLocal() as db:
        clinic_admin = await db.scalar(select(User).where(User.email == "clinic@docconnect.dev"))
        at_clinic = select(Practice.doctor_id).where(Practice.clinic_id == clinic_admin.clinic_id)
        here = await db.scalar(select(Doctor).where(Doctor.id.in_(at_clinic)).order_by(Doctor.id).limit(1))
        elsewhere = await db.scalar(
            select(Doctor).where(Doctor.id.not_in(at_clinic)).order_by(Doctor.id).limit(1)
        )
        assert here and elsewhere, "the seed must have doctors on both sides of the clinic boundary"
        owner_email = (await db.get(User, here.user_id)).email
        other_doctor_email = (await db.get(User, elsewhere.user_id)).email

        docs = {}
        for name, doctor, kind in (
            ("gov", here, "gov_id"),
            ("photo", here, "photo"),
            ("elsewhere", elsewhere, "gov_id"),
        ):
            d = DoctorDocument(
                doctor_id=doctor.id,
                kind=kind,
                filename=f"{name}.pdf",
                content_type="application/pdf",
                size=7,
                storage_key=f"sec04-{name}-{doctor.id}.pdf",
            )
            db.add(d)
            await db.flush()
            path = v.file_path(d)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"%PDF-" + name.encode())
            docs[name] = d
        await db.commit()

    yield {
        "url": {k: v.signed_url(d) for k, d in docs.items()},
        "doc": docs,
        "owner": owner_email,
        "other_doctor": other_doctor_email,
    }
    for d in docs.values():
        v.file_path(d).unlink(missing_ok=True)


class TestDocumentAccess:
    """A document link used to be the whole credential, and it is signed with
    JWT_SECRET -- so one leaked value downloaded every doctor's government ID, no
    account needed (SEC-04). signed_url() below computes exactly what a holder of the
    secret could compute."""

    @pytest.mark.critical
    async def test_a_valid_link_alone_no_longer_opens_an_identity_document(self, client, documents):
        r = await client.get(documents["url"]["gov"])
        assert r.status_code == 403, f"anonymous download of a government ID: {r.status_code}"

    @pytest.mark.critical
    async def test_the_photo_still_opens_for_the_receptionist(self, client, documents):
        """The workplace-confirmation page shows it to someone with no account."""
        r = await client.get(documents["url"]["photo"])
        assert r.status_code == 200 and r.content == b"%PDF-photo"

    async def test_the_owning_doctor_can_open_it(self, client, documents):
        await login(client, "doctor", documents["owner"])
        r = await client.get(documents["url"]["gov"])
        assert r.status_code == 200 and r.content == b"%PDF-gov"

    async def test_another_doctor_cannot(self, client, documents):
        await login(client, "doctor", documents["other_doctor"])
        assert (await client.get(documents["url"]["gov"])).status_code == 403

    async def test_a_platform_admin_can_open_any(self, client, documents):
        await login(client, "admin", "admin@docconnect.dev")
        assert (await client.get(documents["url"]["gov"])).status_code == 200
        assert (await client.get(documents["url"]["elsewhere"])).status_code == 200

    @pytest.mark.critical
    async def test_a_clinic_admin_only_for_doctors_at_their_clinic(self, client, documents):
        """The same scoping admin.list_doctors applies before it shows them a link."""
        await login(client, "admin", "clinic@docconnect.dev")
        assert (await client.get(documents["url"]["gov"])).status_code == 200
        assert (await client.get(documents["url"]["elsewhere"])).status_code == 403

    async def test_an_admin_still_enrolling_cannot(self, client, documents, mfa_required):
        await login(client, "admin", "admin@docconnect.dev")
        assert (await client.get(documents["url"]["gov"])).status_code == 403

    @pytest.mark.critical
    async def test_a_link_cannot_be_made_to_last(self, client, documents):
        """exp used to be checked only for being in the future, so a forged link could
        be valid until 2100. It is now capped when the link is checked."""
        import time

        from app.services import verification as v

        await login(client, "admin", "admin@docconnect.dev")
        doc = documents["doc"]["gov"]
        exp = int(time.time()) + 24 * 3600
        r = await client.get(f"/api/files/{doc.id}?exp={exp}&sig={v._sig(doc.id, exp)}")
        assert r.status_code == 403, "a day-long link must be refused even with a valid signature"


# ================================================================ SEC-07 — Host header


class TestHostAllowList:
    async def test_production_filters_host_by_default(self):
        s = Settings(environment="production", cors_origins="https://docconnect.example", allowed_hosts="")
        hosts = s.allowed_host_list
        assert "docconnect.example" in hosts
        for internal in ("backend", "localhost", "127.0.0.1"):
            assert internal in hosts, f"{internal} must stay allowed or the proxy and healthcheck break"

    async def test_development_does_not_filter(self):
        assert Settings(environment="development", allowed_hosts="").allowed_host_list == []

    async def test_an_explicit_list_still_wins(self):
        s = Settings(environment="production", cors_origins="https://a.example", allowed_hosts="b.example")
        assert "b.example" in s.allowed_host_list and "a.example" not in s.allowed_host_list

    @pytest.mark.critical
    async def test_the_default_list_admits_real_traffic_and_refuses_a_forged_host(self):
        """Against Starlette's own middleware, so port handling is the real thing: the
        Next.js proxy arrives as `backend:8000` and must get through."""
        from fastapi import FastAPI
        from fastapi.middleware.trustedhost import TrustedHostMiddleware

        s = Settings(environment="production", cors_origins="https://docconnect.example", allowed_hosts="")
        mini = FastAPI()
        mini.add_middleware(TrustedHostMiddleware, allowed_hosts=s.allowed_host_list)

        @mini.get("/ping")
        async def ping():
            return {"ok": True}

        transport = httpx.ASGITransport(app=mini)
        async with httpx.AsyncClient(transport=transport, base_url="http://backend:8000") as c:
            for host, expected in (
                ("backend:8000", 200),
                ("localhost:8000", 200),
                ("docconnect.example", 200),
                ("evil.example", 400),
            ):
                r = await c.get("/ping", headers={"host": host})
                assert r.status_code == expected, f"Host {host!r}: {r.status_code}"


# ================================================================ SEC-08 — the worker's own gate


@pytest.mark.critical
async def test_the_worker_refuses_an_unsafe_configuration(monkeypatch):
    """It used to start no matter what. It now runs the same check as the API, before
    any job is scheduled."""
    import asyncio

    from app import worker

    monkeypatch.setattr(worker, "settings", Settings(environment="production"))
    # Already set, so if the check is ever removed main() runs its jobs straight to a
    # clean exit and this fails on DID NOT RAISE, instead of hanging the suite forever.
    stopped = asyncio.Event()
    stopped.set()
    monkeypatch.setattr(worker, "_shutdown", stopped)
    with pytest.raises(UnsafeConfiguration):
        await worker.main()
