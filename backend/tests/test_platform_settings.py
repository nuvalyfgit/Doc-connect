"""Admin-editable platform settings, and the feature flags that now actually gate.

Two changes are covered here.

The commission rate moved out of `.env` and into a table an administrator edits. That
makes it the first piece of *money* in this codebase that a person can change at
runtime, so the tests are about the things that go wrong with such a control: a value
outside its bounds, a value nobody is allowed to set, a change nobody can trace, and a
change that silently rewrites what past bookings owed.

And the feature-flag registry, which had a clean API and zero call sites — `require()`
was never once called, so removing `video_consults` disabled nothing. These assert the
gates exist, which is the only part a reader cannot verify by looking at the registry.
"""

import httpx
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, PlatformSetting
from app.seed import DEMO_PASSWORD, seed
from app.services import platform_settings

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def admin_client():
    """Signed in as the platform (super) admin."""
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post(
            "/api/auth/admin/login",
            json={"email": "admin@docconnect.dev", "password": DEMO_PASSWORD},
        )
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture
async def db():
    """An empty database per test — schema only, no demo data.

    These tests assert on "no row exists", so a row left behind by a neighbour changes
    the answer.
    """
    from app.db import Base, create_all, engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await create_all()
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def patient_client():
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post(
            "/api/auth/patient/login",
            json={"email": "patient@docconnect.dev", "password": DEMO_PASSWORD},
        )
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture
def set_features(monkeypatch):
    """Change ENABLED_FEATURES the way a deploy would, and make the app notice.

    Through the environment rather than by patching `features.enabled`, so the test
    exercises the real path: `Settings` is lru_cached, which is why the cache has to be
    cleared on the way in *and* on the way out — a stale cache would leak this test's
    flags into every test that ran afterwards.
    """
    from app.config import get_settings

    def _set(value: str) -> None:
        monkeypatch.setenv("ENABLED_FEATURES", value)
        get_settings.cache_clear()

    yield _set
    get_settings.cache_clear()


def _in_a_week():
    from datetime import timedelta

    from app.services.clock import today_local

    return today_local() + timedelta(days=7)


async def _practices_by_mode(client, mode: str) -> list[dict]:
    """Every bookable practice of one mode, from the public search."""
    r = await client.get("/api/doctors", params={"limit": 60})
    assert r.status_code == 200, r.text
    return [
        p for d in r.json()["results"] for p in d["practices"] if p["mode"] == mode and p.get("next_slots")
    ]


async def _bookable_video_slot(client) -> tuple[int, str, int]:
    """A video practice with a free slot, plus a profile to book it for."""
    practices = await _practices_by_mode(client, "video")
    assert practices, "expected a video practice with free slots in the demo data"
    profiles = (await client.get("/api/patient/profiles")).json()
    return practices[0]["id"], practices[0]["next_slots"][0], profiles[0]["id"]


# ---------------------------------------------------------------- the service


class TestDefaults:
    async def test_an_empty_table_means_the_environment_value(self, db):
        """The migration inserts nothing on purpose. Until somebody changes the rate,
        MARKETPLACE_COMMISSION_PCT is still the live value — so adding this table
        changed no existing deployment's behaviour."""
        from app.config import get_settings

        assert await db.scalar(select(PlatformSetting)) is None
        assert (
            await platform_settings.get_int(db, "marketplace_commission_pct")
            == get_settings().marketplace_commission_pct
        )

    async def test_every_registry_entry_has_a_usable_default(self, db):
        """A setting whose default is out of its own bounds would be unreadable until
        somebody set it, which is a trap rather than a default."""
        for spec in platform_settings.REGISTRY:
            value = await platform_settings.get_int(db, spec.key)
            assert spec.minimum <= value <= spec.maximum, spec.key

    async def test_an_unknown_key_raises_rather_than_returning_zero(self, db):
        """A typo in a settings key must not look like a configured zero — that is how
        a commission rate silently becomes 0%."""
        with pytest.raises(KeyError):
            await platform_settings.get_int(db, "commission_pct")  # nearly right


class TestValidation:
    @pytest.mark.critical
    async def test_a_rate_above_100_percent_is_refused(self, db):
        """Charging a doctor more than the fee is not a rate, it is an outage with a
        bill attached."""
        with pytest.raises(platform_settings.SettingError):
            await platform_settings.set_int(db, "marketplace_commission_pct", 150, None)

    @pytest.mark.critical
    async def test_a_negative_rate_is_refused(self, db):
        with pytest.raises(platform_settings.SettingError):
            await platform_settings.set_int(db, "marketplace_commission_pct", -1, None)

    async def test_a_non_numeric_value_is_refused_with_a_readable_message(self, db):
        with pytest.raises(platform_settings.SettingError) as e:
            await platform_settings.set_int(db, "marketplace_commission_pct", "ten", None)
        assert "whole number" in str(e.value)

    @pytest.mark.critical
    async def test_an_unregistered_key_cannot_be_created(self, db):
        """The registry is a closed set. Without that, a write creates a row nothing
        reads, and whoever set it believes they changed something."""
        with pytest.raises(platform_settings.SettingError):
            await platform_settings.set_int(db, "secret_backdoor", 1, None)
        assert await db.scalar(select(PlatformSetting)) is None

    async def test_a_value_corrupted_outside_the_app_falls_back_to_the_default(self, db):
        """Bounds are enforced on write, but the row is still reachable by anyone with
        psql. Reading it back must not charge 900%."""
        from app.config import get_settings

        db.add(PlatformSetting(key="marketplace_commission_pct", value="900"))
        await db.commit()
        assert (
            await platform_settings.get_int(db, "marketplace_commission_pct")
            == get_settings().marketplace_commission_pct
        )


class TestAudit:
    @pytest.mark.critical
    async def test_a_change_records_both_the_old_and_the_new_rate(self, db):
        """The question this trail has to answer is "what was the rate in March?", and
        the new value alone cannot answer it."""
        before = await platform_settings.get_int(db, "marketplace_commission_pct")
        await platform_settings.set_int(db, "marketplace_commission_pct", 17, None)
        await db.commit()

        entry = await db.scalar(
            select(AuditLog).where(AuditLog.action == "platform_setting.changed").order_by(AuditLog.id.desc())
        )
        assert entry is not None
        assert entry.entity == "platform_setting"
        assert entry.entity_id == "marketplace_commission_pct"
        assert entry.detail["before"] == before
        assert entry.detail["after"] == 17

    async def test_a_refused_change_leaves_no_audit_entry(self, db):
        """Otherwise the trail fills with changes that never happened."""
        with pytest.raises(platform_settings.SettingError):
            await platform_settings.set_int(db, "marketplace_commission_pct", 101, None)
        await db.rollback()
        assert await db.scalar(select(AuditLog).where(AuditLog.action == "platform_setting.changed")) is None


# ---------------------------------------------------------------- the API


class TestAdminApi:
    async def test_the_screen_lists_every_setting_with_its_live_value(self, admin_client):
        r = await admin_client.get("/api/admin/settings")
        assert r.status_code == 200, r.text
        rows = {s["key"]: s for s in r.json()["settings"]}
        assert set(rows) == {s.key for s in platform_settings.REGISTRY}

        commission = rows["marketplace_commission_pct"]
        assert commission["active"] is True
        assert commission["inactive_reason"] is None
        # Never changed, so there is no "who" to show.
        assert commission["updated_at"] is None

    async def test_payment_settings_say_why_they_do_nothing_yet(self, admin_client):
        """The mistake this avoids is the one the feature registry made: a control that
        looks live, is editable, and is read by nothing."""
        r = await admin_client.get("/api/admin/settings")
        pending = [s for s in r.json()["settings"] if not s["active"]]
        assert pending, "expected the payment settings to be marked inactive"
        for s in pending:
            assert s["inactive_reason"], s["key"]

    @pytest.mark.critical
    async def test_an_admin_can_change_the_rate_and_it_takes_effect(self, admin_client):
        r = await admin_client.put("/api/admin/settings/marketplace_commission_pct", json={"value": 12})
        assert r.status_code == 200, r.text
        assert r.json()["value"] == 12

        async with SessionLocal() as db:
            assert await platform_settings.get_int(db, "marketplace_commission_pct") == 12

        # And the doctor is shown the same number, not the stale environment default.
        r = await admin_client.get("/api/admin/settings")
        assert (
            next(s for s in r.json()["settings"] if s["key"] == "marketplace_commission_pct")["value"] == 12
        )

    async def test_an_out_of_range_rate_is_rejected_with_a_readable_message(self, admin_client):
        r = await admin_client.put("/api/admin/settings/marketplace_commission_pct", json={"value": 500})
        assert r.status_code == 422, r.text
        assert "between 0 and 100" in r.json()["detail"]

    async def test_an_unknown_key_is_rejected(self, admin_client):
        r = await admin_client.put("/api/admin/settings/made_up", json={"value": 1})
        assert r.status_code == 422, r.text

    @pytest.mark.critical
    async def test_a_clinic_admin_cannot_read_or_change_platform_settings(self):
        """A clinic administrator runs one clinic. The platform's commission on every
        doctor is not theirs to see, let alone set to zero."""
        await seed()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            r = await c.post(
                "/api/auth/admin/login",
                json={"email": "clinic@docconnect.dev", "password": DEMO_PASSWORD},
            )
            assert r.status_code == 200, r.text

            assert (await c.get("/api/admin/settings")).status_code == 403
            r = await c.put("/api/admin/settings/marketplace_commission_pct", json={"value": 0})
            assert r.status_code == 403

        # Refused, and nothing was written on the way to refusing.
        async with SessionLocal() as db:
            assert await db.scalar(select(PlatformSetting)) is None

    @pytest.mark.critical
    async def test_signing_out_is_not_enough_to_change_the_rate(self):
        """The endpoint is money. An anonymous caller must not reach it at all."""
        await seed()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            assert (await c.get("/api/admin/settings")).status_code == 401
            r = await c.put("/api/admin/settings/marketplace_commission_pct", json={"value": 0})
            assert r.status_code == 401


# ---------------------------------------------------------------- feature flags


class TestFlagsActuallyGate:
    """Before this, `features.require()` had no call sites anywhere in the codebase.

    These tests are deliberately about the *gate*, not the flag: that `enabled()`
    returns what the configuration says is self-evident from the registry, whereas
    whether anything consults it is exactly what went wrong.
    """

    @pytest.mark.critical
    async def test_video_consults_off_refuses_a_video_booking(self, patient_client, set_features):
        """The failure this prevents: with no 100ms keys the call screen is a
        placeholder, so a confirmed video appointment is a consultation that cannot
        happen — and nothing looks wrong until the patient is in front of a dead link.

        End to end through the real endpoint, and through the real configuration path,
        because the bug was never in `require()` — it was that nobody called it.
        """
        practice_id, slot, profile_id = await _bookable_video_slot(patient_client)

        set_features("waitlist,doctor_self_serve_onboarding")  # video_consults off
        r = await patient_client.post(
            "/api/patient/appointments",
            json={"practice_id": practice_id, "start_at": slot, "profile_id": profile_id},
        )
        assert r.status_code == 503, r.text

        # And with it on, the same request is accepted — so the test is detecting the
        # flag rather than something else wrong with the booking.
        set_features("waitlist,video_consults,doctor_self_serve_onboarding")
        r = await patient_client.post(
            "/api/patient/appointments",
            json={"practice_id": practice_id, "start_at": slot, "profile_id": profile_id},
        )
        assert r.status_code == 201, r.text

    @pytest.mark.critical
    async def test_waitlist_off_refuses_a_join(self, patient_client, set_features):
        practices = await _practices_by_mode(patient_client, "in_clinic")
        assert practices, "expected an in-clinic practice in the demo data"

        set_features("video_consults")  # waitlist off
        r = await patient_client.post(
            "/api/patient/waitlist",
            json={"practice_id": practices[0]["id"], "latest_date": str(_in_a_week())},
        )
        assert r.status_code == 503, r.text

    async def test_an_unknown_flag_is_off_rather_than_on(self):
        """A typo'd flag check must fail closed. `enabled("video_consult")` returning
        True would open a code path nobody reviewed."""
        from app.services import features

        assert features.enabled("video_consult") is False
        assert features.enabled("") is False

    @pytest.mark.critical
    async def test_every_registry_flag_is_checked_somewhere(self):
        """The regression test for the actual bug: a flag nobody consults.

        Scans the application source for each flag name. Crude on purpose — it cannot
        tell a good gate from a bad one, but it does catch the thing that happened,
        which is a registry entry with no reader at all.
        """
        import pathlib

        from app.services import features

        root = pathlib.Path(features.__file__).resolve().parents[1]
        sources = [
            p.read_text(encoding="utf-8")
            for p in root.rglob("*.py")
            # The registry's own file obviously mentions them all.
            if p.name != "features.py"
        ]
        unchecked = [
            flag.name
            for flag in features.REGISTRY
            if not any(f'"{flag.name}"' in s or f"'{flag.name}'" in s for s in sources)
        ]
        # Flags for features that do not exist yet legitimately have no call site.
        not_built = {"payments", "no_show_deposits", "whatsapp", "sms", "email"}
        assert not set(unchecked) - not_built, (
            f"these flags gate nothing: {sorted(set(unchecked) - not_built)}. "
            "Either enforce them with features.require(), or take them out of the "
            "registry — a switch that does nothing is worse than no switch."
        )
