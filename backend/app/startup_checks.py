"""Refuse to start with dev-only settings in a real environment (task P0-04).

Every one of these was a live misconfiguration in this repo at some point, and each is
invisible at runtime — the app looks healthy while, say, handing out OTPs in API
responses. A process that will not boot is far easier to notice than a quiet hole, so
these are errors rather than warnings.

"Protected" means any environment other than development/test/local — so demo and
staging are held to the same standard as production. A public demo with an auth bypass
is still an auth bypass.
"""

import logging

from app.config import DEV_ENVIRONMENTS, Settings

log = logging.getLogger("docconnect.startup")

# Shipped in the repo, therefore public knowledge.
PUBLIC_JWT_SECRET = "dev-only-secret-change-me-0123456789abcdef"  # noqa: S105 - the value we refuse to boot with
MIN_JWT_SECRET_LEN = 32


class UnsafeConfiguration(RuntimeError):
    """Startup refused. The message lists every problem, not just the first."""


def collect_problems(s: Settings) -> list[str]:
    """Every reason this configuration must not serve real traffic."""
    problems: list[str] = []

    if not s.is_protected:
        return problems

    if s.jwt_secret == PUBLIC_JWT_SECRET:
        problems.append(
            "JWT_SECRET is still the value committed to this repository. Anyone can mint "
            "an admin token with it. Generate one: openssl rand -hex 32"
        )
    elif len(s.jwt_secret) < MIN_JWT_SECRET_LEN:
        problems.append(
            f"JWT_SECRET is only {len(s.jwt_secret)} characters; use at least {MIN_JWT_SECRET_LEN}."
        )

    if s.otp_dev_echo:
        problems.append(
            "OTP_DEV_ECHO is on, which returns the one-time code in the API response. "
            "That is an authentication bypass: anyone could sign in as any phone number. "
            "Set OTP_DEV_ECHO=false."
        )

    if not s.cookie_secure:
        problems.append(
            "COOKIE_SECURE is off, so session cookies would be sent over plain HTTP. Set COOKIE_SECURE=true."
        )

    if s.auto_create_tables:
        problems.append(
            "AUTO_CREATE_TABLES is on. Schema changes belong to Alembic here, and "
            "create_all() silently diverges from the migration history. "
            "Set AUTO_CREATE_TABLES=false and run: alembic upgrade head"
        )

    if s.database_url.startswith("sqlite"):
        problems.append(
            "DATABASE_URL points at SQLite, which cannot serve a real deployment "
            "(no concurrent writers, no managed backups). Use PostgreSQL."
        )

    if not s.cors_origin_list or any("localhost" in o or "127.0.0.1" in o for o in s.cors_origin_list):
        problems.append(
            f"CORS_ORIGINS is {s.cors_origins!r}, which is the development default. "
            "Set it to the real site origin."
        )

    if s.run_background_jobs:
        problems.append(
            "RUN_BACKGROUND_JOBS is on, which runs the outbox and reminder loops inside "
            "the API process. That caps the service at one instance: a second one would "
            "double-deliver EMR events and send every patient their reminder twice. "
            "Set RUN_BACKGROUND_JOBS=false and run `python -m app.worker` separately."
        )

    if not s.s3_bucket and not s.uploads_persistent:
        problems.append(
            "Verification documents have nowhere durable to live. They are government "
            "IDs and registration certificates, and on hosting with an ephemeral "
            "filesystem every redeploy destroys them while the database keeps rows "
            "pointing at the files. Either set S3_BUCKET (preferred, since a single "
            "volume is also a single point of loss), or -- if UPLOAD_DIR is genuinely on "
            "a persistent volume that survives a redeploy -- set UPLOADS_PERSISTENT=true "
            "to say so."
        )

    if "video_consults" in s.enabled_feature_list and not all(
        (s.hms_access_key, s.hms_secret, s.hms_template_id, s.hms_subdomain)
    ):
        problems.append(
            "video_consults is in ENABLED_FEATURES but no video provider is configured, "
            "so the call screen is a placeholder. Patients would be able to book and pay "
            "for a consultation that cannot happen, and nothing would look wrong until "
            "one of them was sitting in front of a dead link. Either set the HMS_* keys "
            "(see docs/deploy/integrations.md), or take video_consults out of "
            "ENABLED_FEATURES until you have a provider."
        )

    if not s.admin_mfa_required:
        problems.append(
            "ADMIN_MFA_REQUIRED is off, so an administrator can read every patient record "
            "with a password alone. It is meant to be off only on a laptop, where the dev "
            "compose file sets it. Remove ADMIN_MFA_REQUIRED from this environment."
        )

    if "sms" in s.enabled_feature_list:
        problems.append(
            "sms is in ENABLED_FEATURES, but no SMS provider is built into the app yet: mobile "
            "codes would never arrive, and mobile sign-up would create accounts with no "
            "verified email, getting round the rule that every address is proved first. "
            "Remove sms from ENABLED_FEATURES."
        )

    if s.emr_webhook_url and not s.emr_webhook_secret:
        problems.append(
            "EMR_WEBHOOK_URL is set with no EMR_WEBHOOK_SECRET, so patient events would "
            "be sent unsigned and the receiver could not tell they came from us."
        )

    return problems


def check_production_config(s: Settings) -> None:
    """Raise if this configuration must not serve real traffic."""
    problems = collect_problems(s)
    if not problems:
        if s.is_protected:
            log.info("startup checks passed for ENVIRONMENT=%s", s.environment)
        return

    listed = "\n".join(f"  {i}. {p}" for i, p in enumerate(problems, 1))
    raise UnsafeConfiguration(
        f"Refusing to start: {len(problems)} unsafe setting(s) for "
        f"ENVIRONMENT={s.environment!r}.\n{listed}\n"
        f"(Environments exempt from these checks: {', '.join(sorted(DEV_ENVIRONMENTS))}.)"
    )
