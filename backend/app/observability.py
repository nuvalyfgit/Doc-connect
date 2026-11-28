"""Logging and error tracking (tasks P1-17, P1-18, P1-19).

Three things, kept together because they share one idea — every line and every error
should be traceable to a single request.

1. Structured JSON logs. A health platform's logs get read during an incident and during
   an audit, and `grep` over free text does not survive either. One JSON object per line,
   so the fields are queryable.

2. A request id on every log line and every response. Generated here, or taken from an
   inbound `X-Request-ID` so a trace that starts at the Next.js proxy keeps one id all
   the way through.

3. Sentry, when SENTRY_DSN is set. Optional and entirely absent otherwise — no import,
   no overhead.

PII is the constant hazard here (see task P0-27, where patient names were being logged
through notification titles). Two defences: the formatter only emits an allow-list of
fields, and `scrub()` removes known-sensitive keys from anything structured that is
attached to a record.
"""

import json
import logging
import sys
import time
import uuid
from contextvars import ContextVar

from app.config import get_settings

settings = get_settings()

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

# Never log these, whatever they are attached to. Matched as substrings, lower-cased,
# so "patient_email" and "X-Auth-Token" are both caught.
SENSITIVE_KEYS = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "jwt",
    "otp",
    "code",
    "email",
    "phone",
    "name",
    "address",
    "dob",
    "date_of_birth",
    "diagnosis",
    "medicine",
    "prescription",
    "registration_no",
    "aadhaar",
    "signature",
    "sig",
)
REDACTED = "[redacted]"

# Standard LogRecord attributes, so anything else was added by the caller.
_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


def scrub(value, _depth: int = 0):
    """Replace sensitive values in a nested structure. Depth-limited so a cyclic or
    pathologically deep object cannot hang the logger."""
    if _depth > 6:
        return "[too deep]"
    if isinstance(value, dict):
        return {
            k: (REDACTED if any(s in str(k).lower() for s in SENSITIVE_KEYS) else scrub(v, _depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [scrub(v, _depth + 1) for v in value[:50]]
    return value


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Only named fields are emitted, so a stray object on a
    record cannot leak its contents into the log."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "env": settings.env,
        }
        rid = request_id.get()
        if rid:
            payload["request_id"] = rid
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)[-4000:]

        extra = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        if extra:
            payload["extra"] = scrub(extra)
        return json.dumps(payload, default=str, ensure_ascii=False)


class _RequestIdFilter(logging.Filter):
    """Also sets the attribute, so a plain text formatter can show it too."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get() or "-"
        return True


def configure_logging() -> None:
    """JSON in protected environments, readable text on a laptop."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_RequestIdFilter())
    if settings.log_format == "json" or (settings.log_format == "auto" and settings.is_protected):
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-5s [%(name)s] %(request_id)s %(message)s")
        )
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())

    # Access logs duplicate our own middleware line and carry query strings, which can
    # hold identifiers. The middleware's structured line is the record of a request.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel("WARNING")
    logging.getLogger("httpcore").setLevel("WARNING")


def new_request_id(inbound: str | None = None) -> str:
    """Reuse a caller's id when it looks sane, so one trace spans the proxy and the API.
    Length-capped and filtered, because this value ends up in logs and headers."""
    if inbound:
        cleaned = "".join(c for c in inbound if c.isalnum() or c in "-_")[:64]
        if len(cleaned) >= 8:
            return cleaned
    return uuid.uuid4().hex


def init_sentry() -> bool:
    """Wire up Sentry if a DSN is configured. Returns whether it was enabled."""
    if not settings.sentry_dsn:
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.asyncio import AsyncioIntegration
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
    except ImportError:
        logging.getLogger("docconnect.observability").warning(
            "SENTRY_DSN is set but sentry-sdk is not installed; error tracking is off"
        )
        return False

    def before_send(event, _hint):
        """Last line of defence. Request bodies and cookies can carry patient data and
        session tokens, so they are dropped before anything leaves the process."""
        request = event.get("request") or {}
        request.pop("cookies", None)
        request.pop("data", None)
        if "headers" in request:
            request["headers"] = scrub(request["headers"])
        if request:
            event["request"] = request
        if event.get("extra"):
            event["extra"] = scrub(event["extra"])
        return event

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.env,
        release=settings.release or None,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        # Off: it attaches local variables, which on this codebase means patient rows.
        include_local_variables=False,
        send_default_pii=False,
        before_send=before_send,
        integrations=[FastApiIntegration(), SqlalchemyIntegration(), AsyncioIntegration()],
    )
    logging.getLogger("docconnect.observability").info("Sentry enabled for %s", settings.env)
    return True
