from functools import lru_cache
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Environments that only ever hold throwaway data. Everything else is "protected":
# dev-only defaults are refused at boot (see check_production_config).
DEV_ENVIRONMENTS = frozenset({"development", "test", "local"})
# Where the destructive seeder may run. It drops every table, so a real environment
# is never on this list (task P0-03). "demo" is the public showcase deploy.
SEEDABLE_ENVIRONMENTS = frozenset({"development", "test", "local", "demo"})


class Settings(BaseSettings):
    # The repo-root .env is the single source for every service (see .env.example).
    # Both paths are listed so the backend finds it whether it is started from the
    # repo root or from backend/; the later entry wins if both exist. Inside Docker
    # neither file is present and Compose passes the variables directly.
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        # Aliased fields (the DOCCONNECT_ADMIN_* bootstrap values) stay settable by their
        # field name too. Without this, `Settings(admin_bootstrap_password=...)` is
        # accepted and then silently ignored, which is a quiet way for a check that
        # depends on it to never fire.
        populate_by_name=True,
    )

    app_name: str = "DocConnect API"
    # development | test | demo | staging | production
    environment: str = "development"

    # PostgreSQL in every shared environment, e.g.
    #   postgresql+asyncpg://docconnect:docconnect@localhost:5432/docconnect
    # SQLite is only a convenience for a laptop without Postgres.
    database_url: str = "sqlite+aiosqlite:///./docconnect_dev.db"

    # Dev-only default. Set JWT_SECRET (32+ random bytes) in every real environment.
    jwt_secret: str = "dev-only-secret-change-me-0123456789abcdef"  # noqa: S105 - refused in protected envs by startup_checks
    jwt_algorithm: str = "HS256"
    # Short on purpose: the cookie is re-issued transparently while the session stays
    # live, so this is only the window in which a copied token is useful (task P0-14).
    access_token_minutes: int = 60
    # Session lifetime. Idle slides forward on use; absolute never moves.
    session_idle_minutes: int = 60 * 24 * 14
    session_absolute_days: int = 30
    # Administrators must carry a second factor (task P0-28). Enforced on the admin
    # portal once enrolled; set false only to recover a locked-out deployment.
    admin_mfa_required: bool = True
    totp_issuer: str = "NuvaLyf DocConnect"

    # Cookies are set by the API and reach the browser through the Next.js
    # same-origin proxy, so the frontend never touches the token itself.
    cookie_secure: bool = False

    # Comma-separated. The browser normally reaches the API through the Next.js
    # proxy (same origin), so this only matters for direct API clients.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Create tables on startup from the models. Development and the test suite only:
    # deployed environments run `alembic upgrade head` (tasks P0-10, P0-05).
    auto_create_tables: bool = False

    # Connection pool (task P0-30). pool_pre_ping is the important one: hosting that
    # sleeps idle services drops connections, and without it the first request after a
    # wake fails on a dead one.
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle_seconds: int = 1800
    db_pool_timeout_seconds: int = 30
    # Ceiling on any single query, so one pathological statement cannot pin a
    # connection indefinitely (task P0-31). PostgreSQL only.
    db_statement_timeout_ms: int = 15000

    # Outbound HTTP: 100ms and the EMR webhook (task P0-31).
    http_timeout_seconds: float = 10.0
    http_max_retries: int = 2

    # Host header allow-list, to stop Host-header poisoning. Empty means "accept
    # anything", which is only safe behind a proxy that already filters. Comma-separated.
    allowed_hosts: str = ""
    # Names this service is reached by from inside the private network, always allowed
    # alongside `allowed_hosts`.
    #
    # Without these, setting allowed_hosts breaks the deployment completely rather than
    # visibly: the container healthcheck requests `localhost` and the Next.js proxy
    # requests `http://backend:8000`, so TrustedHostMiddleware answers 400 to the
    # health probe AND to every API call the frontend makes. Allowing them is safe —
    # the backend has no public port, so only something already inside the network can
    # present these names.
    internal_hosts: str = "localhost,127.0.0.1,backend,[::1]"

    # Feature flags (task P1-27). Comma-separated names from
    # app.services.features.REGISTRY. Everything not listed here is off, so a
    # half-finished feature can merge and deploy without being reachable.
    #
    # video_consults is NOT in this default: with no provider configured the call screen
    # is a placeholder, and a bookable video slot that leads to a placeholder is worse
    # than no video at all. The development compose file turns it on explicitly, where
    # exercising the flow in test mode is the point; `startup_checks` refuses to boot a
    # protected environment with it on and no provider.
    enabled_features: str = "waitlist,doctor_self_serve_onboarding"

    # Observability (tasks P1-17, P1-18). log_format "auto" means JSON in protected
    # environments and readable text on a laptop.
    log_level: str = "INFO"
    log_format: str = "auto"  # auto | json | text
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.1
    release: str = ""  # commit SHA, shown on errors so a report maps to a deploy

    # Check new passwords against Have I Been Pwned (k-anonymous: only a 5-char hash
    # prefix is sent, never the password). Fails open (task P0-16).
    password_breach_check: bool = True

    # Rate limits (tasks P0-08, P0-29). Login had none at all, which left the admin
    # portal open to credential stuffing.
    login_max_attempts: int = 8  # per identity+IP, per window
    login_window_seconds: int = 900
    login_lockout_seconds: int = 900
    rate_limit_enabled: bool = True
    # Shared counters across instances. Falls back to in-process when unset, which is
    # correct only while the app runs as a single instance (see task P1-13).
    redis_url: str = ""

    # Platform cut on bookings that came through our search. Bookings through a
    # doctor's own link, walk-ins and QR check-ins are always 0%.
    marketplace_commission_pct: int = 10

    # Mobile OTP. No SMS provider is wired up yet, so in development the code is
    # returned in the API response. Turn this off in any environment real doctors use.
    otp_dev_echo: bool = True

    # Verification documents (task P0-12). Set S3_BUCKET to use object storage;
    # otherwise files go to upload_dir on local disk, which is development only --
    # startup_checks refuses to boot a protected environment without S3, because the
    # local directory is ephemeral on most hosting and silently loses every document.
    s3_bucket: str = ""
    s3_region: str = "ap-south-1"  # health data stays in India
    s3_prefix: str = "doctor-documents"
    s3_endpoint_url: str = ""  # for S3-compatible storage (MinIO, R2)
    upload_dir: str = "./uploads"
    # Set true only when upload_dir is a genuinely persistent volume that survives a
    # redeploy -- a Docker named volume or a mounted disk. It exists so the operator has
    # to make that claim deliberately: on hosting with an ephemeral filesystem (a bare
    # container, Render's default) every redeploy destroys every doctor's government ID
    # while the database keeps rows pointing at the files. S3 is still preferable,
    # because a single volume is also a single point of loss.
    uploads_persistent: bool = False
    max_upload_mb: int = 10

    # Medical registry checks (ABDM HPR / NMC IMR, HFR for facilities).
    # "manual": not connected yet, an admin checks every registration by hand.
    registry_mode: str = "manual"

    # Video consults through 100ms. Leave empty to use the built-in test mode.
    # Template roles: one for the doctor (host) and one for the patient (guest).
    hms_access_key: str = ""
    hms_secret: str = ""
    hms_template_id: str = ""
    hms_subdomain: str = ""  # e.g. "nuvalyf" for nuvalyf.app.100ms.live
    hms_role_doctor: str = "host"
    hms_role_patient: str = "guest"

    # NuvaLyf EMR sync: visit and patient events are POSTed here (signed with
    # HMAC-SHA256 of the body). Empty = not connected; events are recorded as skipped.
    emr_webhook_url: str = ""
    emr_webhook_secret: str = ""

    # Outgoing email over SMTP. Sends the code that proves a new account owns its email
    # address (services/email_codes.py). The credentials are the switch, as for every
    # integration here: with SMTP_HOST and SMTP_FROM set, codes are emailed.
    #
    # Gmail: smtp.gmail.com, port 465, SMTP_SECURE=true, SMTP_USER = the Gmail address,
    # SMTP_PASSWORD = a 16-character App Password (Google Account -> Security -> App
    # passwords; needs 2-Step Verification). The normal account password is refused.
    smtp_host: str = ""
    smtp_port: int = 465
    # true: TLS from the first byte (port 465). false: STARTTLS (port 587). Mail is never
    # sent unencrypted: with false, a server that does not offer STARTTLS is refused.
    smtp_secure: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    # The From header, e.g. 'NuvaLyf <you@gmail.com>'. Gmail only sends as the signed-in
    # address or an alias verified in that account; anything else is rewritten or junked.
    smtp_from: str = ""
    smtp_timeout_seconds: float = 15.0

    # "Continue with Google" for patients (product review 2.5). Off until both the client
    # ID and secret are set: Google Cloud Console -> APIs & Services -> Credentials ->
    # OAuth client ID (type: Web application). Its authorised redirect URI must be
    # GOOGLE_REDIRECT_URI exactly; left empty, that is the first CORS origin followed by
    # /api/auth/patient/google/callback (https://your-domain/api/auth/patient/google/callback).
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""

    # In-app visit reminders (day before and ~2 hours before), checked every 5 minutes.
    reminders_enabled: bool = True

    # Run the outbox and reminder loops inside the API process. Development only: it
    # caps the app at one instance, because two API processes would double-deliver.
    # Deployed environments run `python -m app.worker` instead (task P1-13), and
    # startup_checks refuses to boot a protected environment with this on.
    run_background_jobs: bool = False
    # How long shutdown waits for in-flight background work (task P1-24).
    shutdown_grace_seconds: float = 15.0

    # All clinic times are stored as local wall-clock time in this zone.
    timezone: str = "Asia/Kolkata"

    # ---------------------------------------------------------------- bootstrap only
    #
    # The first platform administrator, read by `python -m app.create_admin`. These are
    # NOT runtime configuration -- nothing on the serving path reads them, and the
    # account they create lives in the database with only its hash stored.
    #
    # They are here rather than read straight from os.environ so that `.env` is the one
    # place every value comes from. Without this, putting the password in `.env` worked
    # inside Docker (Compose injects it) and silently prompted anywhere else, which is
    # the sort of difference that wastes an afternoon.
    #
    # Aliased so the variable names stay DOCCONNECT_ADMIN_*: an unprefixed ADMIN_PASSWORD
    # is the kind of name that collides with something else in a shared environment.
    #
    # Once the administrator exists these have no further purpose, and the app refuses to
    # boot a protected environment that still carries the password (see main.py).
    admin_bootstrap_email: str = Field(default="", validation_alias="DOCCONNECT_ADMIN_EMAIL")
    admin_bootstrap_name: str = Field(default="", validation_alias="DOCCONNECT_ADMIN_NAME")
    admin_bootstrap_password: str = Field(default="", validation_alias="DOCCONNECT_ADMIN_PASSWORD")

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, v: str) -> str:
        """Hosts (Render, Neon, Railway) hand out postgres://...?sslmode=require.
        SQLAlchemy async needs postgresql+asyncpg:// and asyncpg spells it ssl=require."""
        if v.startswith("postgres://"):
            v = "postgresql+asyncpg://" + v[len("postgres://") :]
        elif v.startswith("postgresql://"):
            v = "postgresql+asyncpg://" + v[len("postgresql://") :]
        v = v.replace("sslmode=require", "ssl=require").replace("&channel_binding=require", "")
        return v

    @property
    def env(self) -> str:
        return self.environment.strip().lower()

    @property
    def email_configured(self) -> bool:
        """Whether verification codes can actually be emailed."""
        return bool(self.smtp_host.strip() and self.smtp_from.strip())

    @property
    def is_protected(self) -> bool:
        """True for any environment that may hold real data (demo, staging, production).
        Dev-only defaults are refused there."""
        return self.env not in DEV_ENVIRONMENTS

    @property
    def seeding_allowed(self) -> bool:
        """The seeder drops every table, so it is barred outside throwaway environments."""
        return self.env in SEEDABLE_ENVIRONMENTS

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def public_origin(self) -> str:
        """The site's own address, for links in emails and OAuth redirects: the first CORS
        origin, which in deployed environments is PUBLIC_URL."""
        return (self.cors_origin_list or ["http://localhost:3000"])[0].rstrip("/")

    @property
    def enabled_feature_list(self) -> frozenset[str]:
        return frozenset(f.strip() for f in self.enabled_features.split(",") if f.strip())

    @property
    def allowed_host_list(self) -> list[str]:
        """The public allow-list plus the internal names.

        Empty -- read as "no Host filtering" -- only in development and tests. In a
        protected environment an unset ALLOWED_HOSTS used to mean the same thing, and it
        was unset in production (SEC-07). It now falls back to the host of each CORS
        origin, which in production is PUBLIC_URL: the one hostname the site is served
        on, and a value the compose file already refuses to start without.

        That cannot lock out real traffic. Only the frontend has a public domain; it
        reaches this service as `backend` and the healthcheck as `localhost`, and both
        are in internal_hosts below. The public name is there for completeness. What it
        stops is anything else on the network presenting a forged Host -- harmless
        today, and the classic password-reset-link poisoning the day email arrives.
        """
        public = [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
        if not public and self.is_protected:
            public = [h for h in (urlsplit(o).hostname for o in self.cors_origin_list) if h]
        if not public:
            return []
        internal = [h.strip() for h in self.internal_hosts.split(",") if h.strip()]
        # dict.fromkeys to de-duplicate while keeping order stable for logging.
        return list(dict.fromkeys(public + internal))

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
