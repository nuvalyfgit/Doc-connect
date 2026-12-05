import asyncio
import contextlib
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.config import get_settings
from app.db import create_all
from app.observability import configure_logging, init_sentry, new_request_id, request_id
from app.routers import admin, auth, desk, doctor, google_auth, onboarding, patient, public
from app.startup_checks import check_production_config

settings = get_settings()

# Logging first, so the startup checks below are themselves logged properly.
configure_logging()
log = logging.getLogger("docconnect.api")
_sentry_on = init_sentry()

# Checked at import, before a port is ever bound, so an unsafe configuration fails the
# deploy instead of quietly serving traffic (task P0-04).
check_production_config(settings)

# Loud but deliberately NOT fatal. Without SMTP, new sign-ups cannot receive their
# verification code -- but search, doctor profiles and every verified account still
# work, and refusing to start would take all of that down (a container that will not
# start under Dokploy means no site at all). The sign-up screens say why instead.
if settings.is_protected and not settings.email_configured:
    log.error(
        "SMTP is not configured (SMTP_HOST / SMTP_FROM): new patients and doctors cannot "
        "verify their email, so they cannot sign up. See the Email section of .env.example."
    )

# Google sign-in is optional, so half a configuration only warns: the button stays
# hidden, and this line says why.
if bool(settings.google_client_id.strip()) != bool(settings.google_client_secret.strip()):
    log.warning(
        "Google sign-in is off: set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET "
        "(see docs/deploy/integrations.md, section 4)."
    )

# Swagger UI loads its own assets, so the strict API policy would break these paths.
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Start-up and shutdown.

    Background work lives in `app.worker`, not here (task P1-13). While the outbox and
    reminder loops ran inside this process, the API could not be scaled past a single
    instance: a second one meant double EMR deliveries and duplicate reminders.

    `run_background_jobs` exists for development convenience, so `docker compose up`
    gives a working system without a second container. It is refused in protected
    environments by startup_checks, because that is exactly the configuration that
    silently breaks when a platform scales the service to two instances.
    """
    # Development and tests only. Deployed environments run `alembic upgrade head`
    # (tasks P0-10, P0-05), and startup_checks refuses to boot if this is on there.
    if settings.auto_create_tables:
        await create_all()

    # There used to be a check here that complained about DOCCONNECT_ADMIN_PASSWORD
    # still being set once an administrator existed (task P1-34). It is gone because the
    # variable now has a standing purpose: `db/deploy.sh` runs
    # `create_admin --ensure` on every deploy, so the password is what gives a fresh
    # database -- a new environment, a restored backup, a rebuilt volume -- an
    # administrator with no manual step. Complaining about it on every start would be
    # noise that teaches people to ignore the log. The residual risk (an admin password
    # living in the deployment platform's environment tab) is documented where someone
    # deciding about it will read it: .env.example section 7 and backend/db/README.md.

    tasks: list[asyncio.Task] = []
    if settings.run_background_jobs:
        log.warning(
            "running background jobs inside the API process: development only. "
            "Deployed environments run `python -m app.worker` separately (task P1-13)."
        )
        from app.worker import outbox_worker, reminder_worker

        tasks.append(asyncio.create_task(outbox_worker(), name="outbox"))
        if settings.reminders_enabled:
            tasks.append(asyncio.create_task(reminder_worker(), name="reminders"))

    yield

    # Task P1-24: let in-flight work finish rather than being cut off mid-delivery.
    if tasks:
        from app.worker import _shutdown

        _shutdown.set()
        _done, pending = await asyncio.wait(tasks, timeout=settings.shutdown_grace_seconds)
        for task in pending:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    # Close pooled connections so the database does not wait for them to time out.
    from app.db import engine

    await engine.dispose()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

# Rejects requests with a forged Host header (cache poisoning, password-reset link
# poisoning). Empty list means "trust the proxy in front of us" (task P0-09).
if settings.allowed_host_list:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Task P0-09. Set with setdefault so a route can override any of them."""
    response = await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    # no-referrer also keeps the signed document URLs out of other sites' logs: for
    # /api/files/... the URL *is* the credential (task P0-17).
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    h.setdefault("Cross-Origin-Resource-Policy", "same-site")
    h.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=(), payment=()")
    if not request.url.path.startswith(_DOCS_PATHS):
        # This service answers with JSON and file downloads; it never needs to load
        # anything, and it must never be framed.
        h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; sandbox")
    if settings.cookie_secure:  # i.e. we are behind HTTPS
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.middleware("http")
async def request_context(request: Request, call_next):
    """One id and one structured log line per request (task P1-18), plus the client IP
    the audit log records.

    The id is echoed in `X-Request-ID` so a user reporting a problem can quote it, and
    the same value appears on every log line and Sentry event for that request.
    """
    from app.services.audit import client_ip

    rid = new_request_id(request.headers.get("x-request-id"))
    token = request_id.set(rid)

    fwd = request.headers.get("x-forwarded-for", "")
    ip = fwd.split(",")[0].strip() or (request.client.host if request.client else None)
    client_ip.set(ip)

    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        took_ms = round((time.perf_counter() - started) * 1000, 1)
        # The path template, not request.url.path: a raw path carries ids, and query
        # strings can carry more than that. Keeps log volume bounded too.
        route = request.scope.get("route")
        path = getattr(route, "path", None) or request.url.path
        log.info(
            "%s %s -> %s",
            request.method,
            path,
            status_code,
            extra={
                "http_method": request.method,
                "http_path": path,
                "http_status": status_code,
                "duration_ms": took_ms,
                "client_ip": ip,
            },
        )
        request_id.reset(token)


for r in (
    auth.router,
    google_auth.router,
    onboarding.router,
    public.router,
    patient.router,
    doctor.router,
    admin.router,
    desk.router,
    desk.staff_router,
    desk.invite_router,
):
    app.include_router(r)


@app.get("/api/health")
async def health():
    """Liveness only: is the process up. Deliberately does not touch the database, so
    it stays cheap enough for a load balancer to poll. See /api/ready."""
    return {"ok": True}


@app.get("/api/ready")
async def ready():
    """Readiness: can this instance actually serve requests (task P1-21)."""
    from sqlalchemy import text

    from app.db import SessionLocal

    checks: dict[str, str] = {}
    try:
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {type(e).__name__}"

    from app.services.ratelimit import _get_redis

    client = await _get_redis()
    checks["redis"] = "ok" if client else "not configured"
    # Reported, never a failure: without it existing users still work (see above).
    checks["email"] = "configured" if settings.email_configured else "not configured"

    ok = checks["database"] == "ok"
    from fastapi.responses import JSONResponse

    return JSONResponse({"ok": ok, "checks": checks}, status_code=200 if ok else 503)
