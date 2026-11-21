import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import create_all
from app.routers import admin, auth, doctor, onboarding, patient, public

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Dev/demo convenience. Real production schema changes go through Alembic.
    if settings.auto_create_tables:
        await create_all()
    from app.services.outbox import outbox_loop

    tasks = [asyncio.create_task(outbox_loop())]
    if settings.reminders_enabled:
        from app.services.reminders import reminder_loop

        tasks.append(asyncio.create_task(reminder_loop()))
    yield
    for task in tasks:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def remember_client_ip(request: Request, call_next):
    """The audit log records where each action came from."""
    from app.services.audit import client_ip

    fwd = request.headers.get("x-forwarded-for", "")
    client_ip.set(fwd.split(",")[0].strip() or (request.client.host if request.client else None))
    return await call_next(request)


for r in (auth.router, onboarding.router, public.router, patient.router, doctor.router, admin.router):
    app.include_router(r)


@app.get("/api/health")
async def health():
    return {"ok": True}
