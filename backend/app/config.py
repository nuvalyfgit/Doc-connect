from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "DocConnect API"
    environment: str = "development"

    # PostgreSQL in every shared environment, e.g.
    #   postgresql+asyncpg://docconnect:docconnect@localhost:5432/docconnect
    # SQLite is only a convenience for a laptop without Postgres.
    database_url: str = "sqlite+aiosqlite:///./docconnect_dev.db"

    # Dev-only default. Set JWT_SECRET (32+ random bytes) in every real environment.
    jwt_secret: str = "dev-only-secret-change-me-0123456789abcdef"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12

    # Cookies are set by the API and reach the browser through the Next.js
    # same-origin proxy, so the frontend never touches the token itself.
    cookie_secure: bool = False

    # Comma-separated. The browser normally reaches the API through the Next.js
    # proxy (same origin), so this only matters for direct API clients.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Create tables on startup. On for dev and the demo deploy; switch off once
    # Alembic migrations exist.
    auto_create_tables: bool = True

    # Platform cut on bookings that came through our search. Bookings through a
    # doctor's own link, walk-ins and QR check-ins are always 0%.
    marketplace_commission_pct: int = 10

    # Mobile OTP. No SMS provider is wired up yet, so in development the code is
    # returned in the API response. Turn this off in any environment real doctors use.
    otp_dev_echo: bool = True

    # Verification documents are stored here, outside anything the web server serves.
    upload_dir: str = "./uploads"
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

    # In-app visit reminders (day before and ~2 hours before), checked every 5 minutes.
    reminders_enabled: bool = True

    # All clinic times are stored as local wall-clock time in this zone.
    timezone: str = "Asia/Kolkata"

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, v: str) -> str:
        """Hosts (Render, Neon, Railway) hand out postgres://...?sslmode=require.
        SQLAlchemy async needs postgresql+asyncpg:// and asyncpg spells it ssl=require."""
        if v.startswith("postgres://"):
            v = "postgresql+asyncpg://" + v[len("postgres://"):]
        elif v.startswith("postgresql://"):
            v = "postgresql+asyncpg://" + v[len("postgresql://"):]
        v = v.replace("sslmode=require", "ssl=require").replace("&channel_binding=require", "")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
