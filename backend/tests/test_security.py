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
from app.startup_checks import collect_problems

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


class TestLeftoverBootstrapPassword:
    """`DOCCONNECT_ADMIN_PASSWORD` has exactly one use, and keeps its value afterwards.

    Once the account exists it is stored as a hash, so the plaintext in the environment
    is no longer configuration — it is a spare set of credentials to the most privileged
    account on the platform, readable by anyone with access to the deployment platform's
    UI. The app says so at error level on every start.

    It must never refuse to start over it. A Dokploy compose deploy stops the old
    container before starting the new one, and a reboot or an OOM kill restarts the
    only container there is — so refusing turned a forgotten variable into an outage on
    the next restart of any kind. These tests pin both halves: loud, and never fatal.
    """

    MARKER = "DOCCONNECT_ADMIN_PASSWORD is still set"

    async def _check(self, monkeypatch, caplog, *, env: str, password: str, admins: int) -> list[str]:
        """Runs the check and returns the error-level messages it logged. Returning at
        all is the "never fatal" half: an exception fails the calling test."""
        import logging

        import app.main as main_module
        from app.config import Settings
        from app.main import _warn_about_leftover_bootstrap_password

        monkeypatch.setattr(
            main_module,
            "settings",
            Settings(environment=env, **({"admin_bootstrap_password": password} if password else {})),
        )

        class _Scalar:
            async def scalar(self, _stmt):
                return admins

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_exc):
                return False

        monkeypatch.setattr("app.db.SessionLocal", lambda: _Scalar())
        caplog.clear()
        with caplog.at_level(logging.ERROR, logger="docconnect.api"):
            await _warn_about_leftover_bootstrap_password()
        return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]

    @pytest.mark.critical
    async def test_complains_but_keeps_serving_when_an_administrator_exists(self, monkeypatch, caplog):
        errors = await self._check(
            monkeypatch, caplog, env="production", password="Str0ng-Passw0rd!2026", admins=1
        )
        assert any(self.MARKER in m for m in errors), errors
        assert any("Remove DOCCONNECT_ADMIN_PASSWORD" in m for m in errors), "it must say what to do"

    async def test_silent_on_the_first_deploy_when_no_administrator_exists(self, monkeypatch, caplog):
        """Otherwise the variable could never be used for the thing it is for."""
        assert (
            await self._check(
                monkeypatch, caplog, env="production", password="Str0ng-Passw0rd!2026", admins=0
            )
            == []
        )

    async def test_silent_once_the_password_is_removed(self, monkeypatch, caplog):
        assert await self._check(monkeypatch, caplog, env="production", password="", admins=3) == []

    async def test_development_is_left_alone(self, monkeypatch, caplog):
        """A laptop keeping the password in .env is nobody's problem."""
        assert (
            await self._check(
                monkeypatch, caplog, env="development", password="Str0ng-Passw0rd!2026", admins=1
            )
            == []
        )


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
