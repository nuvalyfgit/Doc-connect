"""Tests for the admin bootstrap CLI (task P0-26).

This is the only way to create an administrator once the seeder is barred from real
environments, so its failure modes matter as much as its happy path.
"""

import pytest
from sqlalchemy import func, select

from app.create_admin import Problem, check_password, create_admin
from app.db import SessionLocal, create_all
from app.models import AuditLog, Clinic, Role, User
from app.security import verify_password

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def db_ready():
    await create_all()


@pytest.fixture
def password(monkeypatch):
    pw = "Str0ng-Passw0rd!2026"
    monkeypatch.setenv("DOCCONNECT_ADMIN_PASSWORD", pw)
    return pw


# ---------------------------------------------------------------- password rules


@pytest.mark.parametrize(
    "pw",
    [
        "Demo@1234",  # the password app/seed.py ships with
        "password",
        "changeme",
        "DOCCONNECT",  # banned list is case-insensitive
        "dev-only-secret-change-me-0123456789abcdef",  # the dev JWT secret
    ],
)
@pytest.mark.critical
async def test_known_defaults_are_refused(pw):
    with pytest.raises(Problem, match="known default"):
        check_password(pw)


async def test_short_password_is_refused():
    with pytest.raises(Problem, match="at least 12"):
        check_password("Sh0rt!aA")


async def test_password_needs_three_character_classes():
    with pytest.raises(Problem, match="three of"):
        check_password("alllowercase1")  # 13 chars, only 2 classes


async def test_a_long_passphrase_is_accepted_without_symbols():
    """16+ characters is strong on length alone, so the class rule is lifted there."""
    check_password("correct horse battery staple")


async def test_a_good_password_passes():
    check_password("Str0ng-Passw0rd!2026")


# ---------------------------------------------------------------- argument checks


@pytest.mark.critical
async def test_address_the_login_endpoint_would_refuse_is_refused(db_ready, password):
    """A looser check here would create an administrator who cannot sign in, because
    app.schemas.LoginIn validates with EmailStr."""
    with pytest.raises(Problem, match=r"cannot sign in|not an address"):
        await create_admin("ops@test.invalid", "Ops Lead", "super_admin", None)


async def test_clinic_admin_requires_a_clinic(db_ready, password):
    with pytest.raises(Problem, match="needs --clinic-id"):
        await create_admin("desk@example.com", "Front Desk", "clinic_admin", None)


async def test_super_admin_rejects_a_clinic(db_ready, password):
    with pytest.raises(Problem, match="doesn't apply"):
        await create_admin("boss@example.com", "Boss", "super_admin", 1)


async def test_unknown_clinic_is_refused(db_ready, password):
    with pytest.raises(Problem, match="No clinic with id"):
        await create_admin("desk2@example.com", "Desk", "clinic_admin", 999999)


async def test_short_name_is_refused(db_ready, password):
    with pytest.raises(Problem, match="full name"):
        await create_admin("x@example.com", "X", "super_admin", None)


# ---------------------------------------------------------------- happy path


@pytest.mark.critical
async def test_creates_a_usable_super_admin(db_ready, password):
    user_id = await create_admin("newboss@example.com", "New Boss", "super_admin", None)

    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        assert user.role is Role.super_admin
        assert user.email == "newboss@example.com"
        assert user.is_active
        assert user.clinic_id is None
        # The stored hash must verify, or the account cannot sign in.
        assert verify_password(password, user.password_hash)
        assert password not in user.password_hash

        logged = await db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.action == "admin.bootstrap",
                AuditLog.entity_id == str(user_id),
            )
        )
        assert logged == 1


async def test_email_is_normalised_and_duplicates_are_refused(db_ready, password):
    await create_admin("  MixedCase@Example.com  ", "Mixed Case", "super_admin", None)

    async with SessionLocal() as db:
        assert await db.scalar(select(User.id).where(User.email == "mixedcase@example.com"))

    # Same address in a different case must not create a second account.
    with pytest.raises(Problem, match="already exists"):
        await create_admin("MIXEDCASE@EXAMPLE.COM", "Impostor", "super_admin", None)


async def test_creates_a_clinic_admin_scoped_to_its_clinic(db_ready, password):
    async with SessionLocal() as db:
        clinic = Clinic(name="Test Clinic", address="1 Road", locality="Baner", city="Pune")
        db.add(clinic)
        await db.commit()
        clinic_id = clinic.id

    user_id = await create_admin("desk3@example.com", "Desk Three", "clinic_admin", clinic_id)

    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        assert user.role is Role.clinic_admin
        assert user.clinic_id == clinic_id


# ---------------------------------------------------- bootstrap values from .env


class TestBootstrapFromEnv:
    """The three DOCCONNECT_ADMIN_* values may live in `.env` like everything else.

    The trap this closes: `create_admin` used to read `os.environ` only. Inside Docker
    that works, because Compose injects the variables — but running the same command
    outside Docker silently fell through to an interactive prompt, because `.env` is
    read by pydantic-settings and nothing else. Same file, same command, different
    behaviour.
    """

    async def test_the_environment_beats_the_env_file(self, monkeypatch):
        """So a one-off `DOCCONNECT_ADMIN_PASSWORD=... python -m app.create_admin`
        always wins over whatever the file happens to say."""
        from app.config import Settings, get_settings
        from app.create_admin import bootstrap_value

        monkeypatch.setattr(get_settings, "__wrapped__", lambda: Settings(), raising=False)
        monkeypatch.setenv("DOCCONNECT_ADMIN_EMAIL", "inline@example.com")
        assert bootstrap_value("DOCCONNECT_ADMIN_EMAIL", "admin_bootstrap_email") == "inline@example.com"

    async def test_the_env_file_is_used_when_the_environment_is_empty(self, monkeypatch):
        from app.create_admin import bootstrap_value

        monkeypatch.delenv("DOCCONNECT_ADMIN_NAME", raising=False)
        # Stand in for a value loaded from `.env`.
        import app.config as config

        cached = config.get_settings()
        monkeypatch.setattr(cached, "admin_bootstrap_name", "From Dot Env")
        assert bootstrap_value("DOCCONNECT_ADMIN_NAME", "admin_bootstrap_name") == "From Dot Env"

    async def test_missing_values_are_refused_with_a_message_naming_the_variable(self, monkeypatch):
        """`--email` is no longer required, so the failure has to say where to put it."""
        import app.config as config
        from app.create_admin import resolve_identity

        for var in ("DOCCONNECT_ADMIN_EMAIL", "DOCCONNECT_ADMIN_NAME"):
            monkeypatch.delenv(var, raising=False)
        cached = config.get_settings()
        monkeypatch.setattr(cached, "admin_bootstrap_email", "")
        monkeypatch.setattr(cached, "admin_bootstrap_name", "")

        with pytest.raises(Problem, match="DOCCONNECT_ADMIN_EMAIL"):
            resolve_identity(None, None)
        with pytest.raises(Problem, match="DOCCONNECT_ADMIN_NAME"):
            resolve_identity("someone@example.com", None)

    @pytest.mark.critical
    async def test_the_alias_keeps_the_documented_variable_names(self):
        """The settings fields are aliased so the variables stay DOCCONNECT_ADMIN_*.
        If an alias is ever dropped, every deployment's `.env` stops being read and the
        bootstrap silently falls back to prompting."""
        import os

        from app.config import Settings

        env = {
            "DOCCONNECT_ADMIN_EMAIL": "alias@example.com",
            "DOCCONNECT_ADMIN_NAME": "Alias Check",
            "DOCCONNECT_ADMIN_PASSWORD": "Str0ng-Passw0rd!2026",
        }
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            s = Settings()
            assert s.admin_bootstrap_email == "alias@example.com"
            assert s.admin_bootstrap_name == "Alias Check"
            assert s.admin_bootstrap_password == "Str0ng-Passw0rd!2026"
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


# ---------------------------------------------------------------- ensure (every deploy)


class TestEnsureAdmin:
    """`python -m app.create_admin --ensure`, which `db/deploy.sh` runs on every deploy.

    Three properties, and each one is load-bearing:

    * idempotent, so the second deploy does not try to create the account again;
    * it never touches an existing account, so nobody can take the most privileged
      account on the platform by editing an environment variable and redeploying;
    * it never exits non-zero, because it is chained ahead of uvicorn with `&&` -- any
      failure here would mean the API does not start at all. That was the shape of task
      P1-34, where a start-up check that refused to boot over a leftover variable turned
      a forgotten line into an outage on the next restart.
    """

    @pytest.fixture
    async def empty_db(self):
        """No users at all: a first deploy, a new environment, a restored backup."""
        from app.db import Base, engine

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    @pytest.fixture
    def configured(self, monkeypatch, password):
        monkeypatch.setenv("DOCCONNECT_ADMIN_EMAIL", "boot@example.com")
        monkeypatch.setenv("DOCCONNECT_ADMIN_NAME", "Boot Strap")
        return "boot@example.com"

    async def _supers(self) -> list[User]:
        async with SessionLocal() as db:
            return list(await db.scalars(select(User).where(User.role == Role.super_admin)))

    @pytest.mark.critical
    async def test_creates_the_administrator_on_an_empty_database(self, empty_db, configured, password):
        from app.create_admin import ensure_admin

        assert await ensure_admin() == 0
        supers = await self._supers()
        assert [u.email for u in supers] == [configured]
        assert verify_password(password, supers[0].password_hash), "the configured password must work"

    @pytest.mark.critical
    async def test_running_it_again_changes_nothing(self, empty_db, configured, password):
        """The second deploy, and every one after it. Exactly one account, same hash,
        and still exit 0 -- if this ever returned non-zero, every deploy after the
        first would fail to start the API."""
        from app.create_admin import ensure_admin

        assert await ensure_admin() == 0
        first = (await self._supers())[0]
        before = first.password_hash

        assert await ensure_admin() == 0
        assert await ensure_admin() == 0

        supers = await self._supers()
        assert len(supers) == 1, f"created {len(supers)} administrators across three runs"
        assert supers[0].password_hash == before, "it must not re-hash or reset the password"

    @pytest.mark.critical
    async def test_a_changed_password_does_not_reset_the_existing_account(
        self, empty_db, configured, monkeypatch, password
    ):
        """Otherwise anyone who can edit the deployment platform's environment tab owns
        the super_admin account: change the variable, redeploy, sign in."""
        from app.create_admin import ensure_admin

        await ensure_admin()
        original = (await self._supers())[0].password_hash

        monkeypatch.setenv("DOCCONNECT_ADMIN_PASSWORD", "A-Totally-D1fferent-Pass!")
        assert await ensure_admin() == 0

        after = (await self._supers())[0]
        assert after.password_hash == original
        assert verify_password(password, after.password_hash), "the original password still signs in"
        assert not verify_password("A-Totally-D1fferent-Pass!", after.password_hash)

    async def test_a_different_address_does_not_add_a_second_administrator(
        self, empty_db, configured, monkeypatch, password
    ):
        """Editing the address must not quietly accumulate administrators. Adding one on
        purpose is `create_admin --email ...`, which is explicit about it."""
        from app.create_admin import ensure_admin

        await ensure_admin()
        monkeypatch.setenv("DOCCONNECT_ADMIN_EMAIL", "someone-else@example.com")
        assert await ensure_admin() == 0

        assert [u.email for u in await self._supers()] == [configured]

    @pytest.mark.critical
    @pytest.mark.parametrize(
        ("name", "env"),
        [
            ("nothing configured", {}),
            ("email only", {"DOCCONNECT_ADMIN_EMAIL": "x@example.com"}),
            ("password only", {"DOCCONNECT_ADMIN_PASSWORD": "Str0ng-Passw0rd!2026"}),
            (
                "weak password",
                {
                    "DOCCONNECT_ADMIN_EMAIL": "x@example.com",
                    "DOCCONNECT_ADMIN_NAME": "X Y",
                    "DOCCONNECT_ADMIN_PASSWORD": "Demo@1234",
                },
            ),
            (
                "unusable address",
                {
                    "DOCCONNECT_ADMIN_EMAIL": "not-an-address",
                    "DOCCONNECT_ADMIN_NAME": "X Y",
                    "DOCCONNECT_ADMIN_PASSWORD": "Str0ng-Passw0rd!2026",
                },
            ),
        ],
    )
    async def test_never_fails_the_deploy(self, empty_db, monkeypatch, name, env):
        """Every one of these is a reason NOT to create an administrator, and none of
        them is a reason to stop the platform serving patients and doctors."""
        from app.create_admin import ensure_admin

        for key in ("DOCCONNECT_ADMIN_EMAIL", "DOCCONNECT_ADMIN_NAME", "DOCCONNECT_ADMIN_PASSWORD"):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setattr("app.create_admin.bootstrap_value", lambda var, _field: env.get(var, ""))

        assert await ensure_admin() == 0, f"{name} must not fail the deploy"
        assert await self._supers() == [], f"{name} must not have created an administrator"

    async def test_an_existing_administrator_is_left_alone_even_if_deactivated(
        self, empty_db, configured, password
    ):
        """Deactivating an administrator is deliberate. Silently restoring access on the
        next deploy would be worse than being locked out of a server you can still get a
        shell on."""
        from app.create_admin import ensure_admin

        await ensure_admin()
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.role == Role.super_admin))
            user.is_active = False
            await db.commit()

        assert await ensure_admin() == 0
        supers = await self._supers()
        assert len(supers) == 1 and supers[0].is_active is False

    async def test_the_creation_is_written_to_the_audit_log(self, empty_db, configured, password):
        """Same as the manual path: an account decision is never silent."""
        from app.create_admin import ensure_admin

        await ensure_admin()
        async with SessionLocal() as db:
            entry = await db.scalar(select(AuditLog).where(AuditLog.action == "admin.bootstrap"))
        assert entry is not None
        assert entry.detail["email"] == configured
        assert entry.detail["first_super_admin"] is True
        assert entry.actor_user_id is None, "nobody was signed in: this ran on the host"
        assert entry.entity == "user"
