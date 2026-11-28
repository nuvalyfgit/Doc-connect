"""The admin overview rewrite (task P2-06).

It went from ~33 sequential queries to 3. A rewrite like that is only safe if the
numbers are provably unchanged, so these recompute every field the slow, obvious way
and compare — and then assert the query count, because the point of the change was the
round trips, and nothing else would notice if they crept back.
"""

import httpx
import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    Clinic,
    Doctor,
    Role,
    User,
    VerificationStatus,
)
from app.seed import DEMO_PASSWORD, seed
from app.services.clock import today_local
from tests.conftest import QueryCounter

pytestmark = pytest.mark.asyncio

WINDOW_DAYS = 29
CHART_DAYS = 14


@pytest.fixture
async def admin_client():
    await seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post(
            "/api/auth/admin/login",
            json={"email": "admin@docconnect.dev", "password": DEMO_PASSWORD},
        )
        assert r.status_code == 200, r.text
        yield c


async def expected_values() -> dict:
    """Every figure, recomputed independently of the endpoint's own SQL."""
    from datetime import timedelta

    today = today_local()
    window_start = today - timedelta(days=WINDOW_DAYS)
    chart_start = today - timedelta(days=CHART_DAYS - 1)

    async with SessionLocal() as db:

        async def count(*where):
            return await db.scalar(select(func.count(Appointment.id)).where(*where)) or 0

        revenue = (
            await db.scalar(
                select(func.coalesce(func.sum(Appointment.fee), 0)).where(
                    Appointment.status == AppointmentStatus.completed,
                    Appointment.visit_date >= window_start,
                )
            )
            or 0
        )
        total_30 = await count(Appointment.visit_date >= window_start)
        cancelled_30 = await count(
            Appointment.visit_date >= window_start,
            Appointment.status.in_((AppointmentStatus.cancelled, AppointmentStatus.no_show)),
        )
        daily = []
        for i in range(CHART_DAYS):
            d = chart_start + timedelta(days=i)
            daily.append(
                {
                    "date": d.isoformat(),
                    "booked": await count(
                        Appointment.visit_date == d,
                        Appointment.status != AppointmentStatus.cancelled,
                    ),
                    "completed": await count(
                        Appointment.visit_date == d,
                        Appointment.status == AppointmentStatus.completed,
                    ),
                }
            )
        return {
            "today": await count(
                Appointment.visit_date == today,
                Appointment.status != AppointmentStatus.cancelled,
            ),
            "live_now": await count(
                Appointment.visit_date == today,
                Appointment.status == AppointmentStatus.in_consult,
            ),
            "waiting_now": await count(
                Appointment.visit_date == today,
                Appointment.status.in_((AppointmentStatus.confirmed, AppointmentStatus.checked_in)),
            ),
            "revenue_30d": int(revenue),
            "doctors": await db.scalar(
                select(func.count(Doctor.id)).where(Doctor.verification_status == VerificationStatus.verified)
            )
            or 0,
            "pending_verification": await db.scalar(
                select(func.count(Doctor.id)).where(Doctor.verification_status == VerificationStatus.pending)
            )
            or 0,
            "clinics": await db.scalar(select(func.count(Clinic.id))) or 0,
            "patients": await db.scalar(select(func.count(User.id)).where(User.role == Role.patient)) or 0,
            "drop_rate_30d": round(100 * cancelled_30 / total_30) if total_30 else 0,
            "daily": daily,
        }


async def test_the_rewrite_returns_the_same_numbers(admin_client):
    got = (await admin_client.get("/api/admin/overview")).json()
    want = await expected_values()

    for field in (
        "today",
        "live_now",
        "waiting_now",
        "revenue_30d",
        "doctors",
        "pending_verification",
        "clinics",
        "patients",
        "drop_rate_30d",
    ):
        assert got[field] == want[field], f"{field}: got {got[field]}, expected {want[field]}"


async def test_the_daily_series_matches_day_for_day(admin_client):
    got = (await admin_client.get("/api/admin/overview")).json()["daily"]
    want = (await expected_values())["daily"]

    assert len(got) == CHART_DAYS, "the chart must always span 14 days"
    assert [d["date"] for d in got] == [d["date"] for d in want], "dates or order differ"
    for g, w in zip(got, want, strict=True):
        assert g == w, f"{g['date']}: got {g}, expected {w}"


async def test_quiet_days_are_present_as_zero(admin_client):
    """A missing day would compress the gap and make the chart lie about a quiet
    stretch, rather than showing it."""
    daily = (await admin_client.get("/api/admin/overview")).json()["daily"]
    assert all("booked" in d and "completed" in d for d in daily)
    assert all(isinstance(d["booked"], int) for d in daily)


async def test_by_mode_totals_agree_with_the_window(admin_client):
    from datetime import timedelta

    got = (await admin_client.get("/api/admin/overview")).json()
    async with SessionLocal() as db:
        total = (
            await db.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.visit_date >= today_local() - timedelta(days=WINDOW_DAYS)
                )
            )
            or 0
        )
    assert sum(got["by_mode_30d"].values()) == total


async def test_it_is_a_handful_of_queries_not_dozens(admin_client):
    """The whole point of the rewrite. The dashboard polls this every 30 seconds, so
    a regression here is ~66 queries a minute per open tab."""
    with QueryCounter() as counter:
        r = await admin_client.get("/api/admin/overview")
    assert r.status_code == 200

    assert counter.count <= 8, (
        f"the overview issued {counter.count} queries; it was rewritten down to a "
        f"handful and should stay there:\n" + "\n".join(f"  {q}" for q in counter.statements)
    )
