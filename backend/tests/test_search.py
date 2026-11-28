"""Doctor search behaviour (tasks P2-01, P2-02, P2-03, P2-05).

Written before the rewrite that pushes filtering and paging into SQL, so the
observable behaviour is pinned first and the rewrite has something to be checked
against. Search is the patient's front door; a regression here is invisible in a code
review and obvious to whoever cannot find their doctor.
"""

import httpx
import pytest
from sqlalchemy import event, select

from app.db import SessionLocal, engine
from app.main import app
from app.models import Clinic, Doctor, Practice, VerificationStatus
from app.seed import seed

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def client():
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def search(client, **params) -> dict:
    r = await client.get("/api/doctors", params=params)
    assert r.status_code == 200, r.text
    return r.json()


class QueryCounter:
    def __init__(self) -> None:
        self.count = 0

    def __enter__(self):
        event.listen(engine.sync_engine, "before_cursor_execute", self._on)
        return self

    def __exit__(self, *_):
        event.remove(engine.sync_engine, "before_cursor_execute", self._on)
        return False

    def _on(self, _c, _cur, statement, *_rest):
        if not statement.strip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT")):
            self.count += 1


# ---------------------------------------------------------------- visibility


@pytest.mark.critical
async def test_only_verified_doctors_appear(client):
    """The three verification gates exist to keep unverified doctors out of search.
    If this ever passes something through, the whole design is moot."""
    body = await search(client)
    ids = {d["id"] for d in body["results"]}

    async with SessionLocal() as db:
        unverified = set(
            (
                await db.scalars(
                    select(Doctor.id).where(Doctor.verification_status != VerificationStatus.verified)
                )
            ).all()
        )
    assert ids
    assert not (ids & unverified), "an unverified doctor is visible to patients"


@pytest.mark.critical
async def test_every_result_has_at_least_one_bookable_practice(client):
    body = await search(client)
    for d in body["results"]:
        assert d["practices"], f"doctor {d['id']} has no bookable practice but is listed"


# ---------------------------------------------------------------- text search


@pytest.mark.critical
async def test_a_symptom_finds_the_right_specialty(client):
    """ "skin" is a keyword on Dermatologist, not a word in any doctor's name — this is
    the symptom-to-specialty mapping patients actually use."""
    body = await search(client, q="skin")
    assert body["results"]
    assert all(d["specialty"]["slug"] == "dermatologist" for d in body["results"])


async def test_another_symptom_maps_to_its_specialty(client):
    body = await search(client, q="tooth pain")
    assert body["results"]
    assert any(d["specialty"]["slug"] == "dentist" for d in body["results"])


async def test_searching_a_doctors_name_finds_them(client):
    async with SessionLocal() as db:
        d = await db.scalar(
            select(Doctor).where(Doctor.verification_status == VerificationStatus.verified).limit(1)
        )
        await db.refresh(d, ["user"])
        full_name = d.user.full_name
        doctor_id = d.id

    surname = full_name.replace("Dr. ", "").split()[-1]
    body = await search(client, q=surname)
    assert doctor_id in {x["id"] for x in body["results"]}, f"searching {surname!r} missed them"


async def test_search_is_case_insensitive(client):
    lower = await search(client, q="skin")
    upper = await search(client, q="SKIN")
    assert {d["id"] for d in lower["results"]} == {d["id"] for d in upper["results"]}


async def test_nonsense_returns_nothing_rather_than_everything(client):
    """A query that matches nothing must not fall back to the full directory."""
    body = await search(client, q="zzzzqqqxnotathing")
    assert body["results"] == []
    assert body["count"] == 0


async def test_an_empty_query_lists_everyone_bookable(client):
    body = await search(client)
    assert len(body["results"]) >= 5


# ---------------------------------------------------------------- filters


async def test_specialty_filter(client):
    body = await search(client, specialty="dentist")
    assert body["results"]
    assert all(d["specialty"]["slug"] == "dentist" for d in body["results"])


async def test_mode_filter_returns_only_that_mode(client):
    body = await search(client, mode="video")
    assert body["results"]
    for d in body["results"]:
        assert all(p["mode"] == "video" for p in d["practices"])


async def test_city_filter_keeps_video_practices(client):
    """A video consult has no city, so filtering by city must not hide it — the doctor
    is reachable from anywhere."""
    async with SessionLocal() as db:
        city = await db.scalar(select(Clinic.city).where(Clinic.is_active).limit(1))

    body = await search(client, city=city)
    assert body["results"]
    for d in body["results"]:
        for p in d["practices"]:
            assert p["mode"] == "video" or p["clinic"]["city"].lower() == city.lower()


async def test_locality_filter(client):
    async with SessionLocal() as db:
        locality = await db.scalar(select(Clinic.locality).where(Clinic.is_active).limit(1))

    body = await search(client, locality=locality)
    for d in body["results"]:
        assert any(
            p["clinic"] and p["clinic"]["locality"].lower() == locality.lower() for p in d["practices"]
        )


async def test_max_fee_excludes_dearer_practices(client):
    async with SessionLocal() as db:
        fees = sorted((await db.scalars(select(Practice.fee).where(Practice.is_active))).all())
    cap = fees[len(fees) // 2]

    body = await search(client, max_fee=cap)
    for d in body["results"]:
        assert all(p["fee"] <= cap for p in d["practices"])
        assert d["min_fee"] <= cap


async def test_gender_filter(client):
    body = await search(client, gender="female")
    assert all(d["gender"] == "female" for d in body["results"])


async def test_filters_combine(client):
    body = await search(client, q="skin", mode="in_clinic", max_fee=100000)
    for d in body["results"]:
        assert d["specialty"]["slug"] == "dermatologist"
        assert all(p["mode"] == "in_clinic" for p in d["practices"])


# ---------------------------------------------------------------- sorting


async def test_sort_by_fee_is_ascending(client):
    body = await search(client, sort="fee")
    fees = [d["min_fee"] for d in body["results"]]
    assert fees == sorted(fees)


async def test_sort_by_experience_is_descending(client):
    body = await search(client, sort="experience")
    years = [d["experience_years"] for d in body["results"]]
    assert years == sorted(years, reverse=True)


async def test_sort_by_soonest_puts_available_doctors_first(client):
    body = await search(client, sort="soonest")
    available = [d["next_available"] for d in body["results"] if d["next_available"]]
    assert available == sorted(available)
    # Anyone with no availability sorts after everyone who has some.
    first_empty = next((i for i, d in enumerate(body["results"]) if not d["next_available"]), None)
    if first_empty is not None:
        assert all(not d["next_available"] for d in body["results"][first_empty:])


async def test_best_sort_prefers_a_relevant_match(client):
    """The ranking promise: relevance first, and no paid placement anywhere in it."""
    body = await search(client, q="skin", sort="best")
    assert body["results"]
    assert body["results"][0]["specialty"]["slug"] == "dermatologist"


# ---------------------------------------------------------------- paging


async def test_limit_caps_the_results(client):
    body = await search(client, limit=3)
    assert len(body["results"]) <= 3


async def test_count_is_the_total_not_the_page_size(client):
    """`count` tells the UI how many matched, so it must not be the page length."""
    full = await search(client, limit=100)
    page = await search(client, limit=2)
    assert page["count"] == full["count"]
    if full["count"] > 2:
        assert len(page["results"]) == 2
        assert page["count"] > len(page["results"])


async def test_limit_is_validated(client):
    assert (await client.get("/api/doctors", params={"limit": 0})).status_code == 422
    assert (await client.get("/api/doctors", params={"limit": 101})).status_code == 422


# ---------------------------------------------------------------- shape


async def test_a_result_carries_what_the_card_needs(client):
    body = await search(client, q="skin")
    d = body["results"][0]
    for field in (
        "id",
        "name",
        "slug",
        "specialty",
        "experience_years",
        "rating",
        "review_count",
        "on_time_pct",
        "practices",
        "next_available",
        "min_fee",
    ):
        assert field in d, f"missing {field}"
    assert "_rel" not in d, "the internal relevance score must not leak to the client"

    p = d["practices"][0]
    for field in ("id", "mode", "fee", "next_day", "next_slots"):
        assert field in p, f"practice missing {field}"


async def test_available_today_only_returns_doctors_free_today(client):
    from app.services.clock import today_local

    body = await search(client, available_today=True)
    today = today_local().isoformat()
    for d in body["results"]:
        assert d["next_available"], "available_today returned a doctor with no slot"
        assert d["next_available"][:10] == today


# ---------------------------------------------------------------- cost


async def test_search_does_not_scale_its_query_count_with_the_directory(client):
    """The structural problem this endpoint was flagged for: it loaded every verified
    doctor and every one of their practices on every search, then filtered in Python.

    This pins the query count so the rewrite can be measured, and so a future change
    that reintroduces a per-doctor or per-practice query is caught.
    """
    with QueryCounter() as counter:
        await search(client, q="skin")
    assert counter.count <= 12, f"search issued {counter.count} queries"
