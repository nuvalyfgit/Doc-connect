"""Outgoing email over SMTP.

Standard library only (smtplib), run in a worker thread so a slow mail server cannot
stall the event loop for every other request. Never unencrypted: SMTP_SECURE=true means
TLS from the first byte (port 465, what Gmail calls SSL); false means STARTTLS (587),
and a server that does not offer STARTTLS is refused rather than spoken to in the clear.

Check a configuration by sending yourself one message:

    docker compose exec backend python -m app.services.mailer you@example.com
"""

import asyncio
import logging
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from app.config import Settings, get_settings

log = logging.getLogger("docconnect.mailer")


class MailNotConfigured(RuntimeError):
    """SMTP_HOST or SMTP_FROM is not set."""


class MailFailed(RuntimeError):
    """The server refused, timed out or could not be reached. The message is safe to log:
    it never contains the password."""


def build(s: Settings, to: str, subject: str, text: str, html: str | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    # Domain of the sender, so the Message-ID does not leak this container's hostname.
    domain = parseaddr(s.smtp_from)[1].rpartition("@")[2] or None
    msg["Message-ID"] = make_msgid(domain=domain)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def _deliver(s: Settings, msg: EmailMessage) -> None:
    """Blocking: runs in a thread. Raises MailFailed with a readable reason."""
    context = ssl.create_default_context()
    try:
        if s.smtp_secure:
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(
                s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context
            )
        else:
            smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        with smtp:
            if not s.smtp_secure:
                smtp.ehlo()
                if not smtp.has_extn("starttls"):
                    raise MailFailed(
                        f"{s.smtp_host} does not offer STARTTLS, and mail is never sent "
                        "unencrypted. Use port 465 with SMTP_SECURE=true."
                    )
                smtp.starttls(context=context)
                smtp.ehlo()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    except MailFailed:
        raise
    except smtplib.SMTPAuthenticationError as e:
        # Gmail answers 534/535 here when given the account password instead of an App
        # Password; its own text says so, and it contains no secret.
        detail = e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else e.smtp_error
        raise MailFailed(f"{s.smtp_host} refused the sign-in ({e.smtp_code}): {detail}") from None
    except (smtplib.SMTPException, OSError) as e:  # TimeoutError and ssl.SSLError are OSErrors
        raise MailFailed(
            f"could not send through {s.smtp_host}:{s.smtp_port}: {type(e).__name__}: {e}"
        ) from None


async def send(to: str, subject: str, text: str, html: str | None = None) -> None:
    """Send one message, or raise MailNotConfigured / MailFailed."""
    s = get_settings()
    if not s.email_configured:
        raise MailNotConfigured("SMTP_HOST and SMTP_FROM are not set")
    msg = build(s, to, subject, text, html)
    # A ceiling above smtplib's own per-operation timeout: a server that answers just
    # inside the limit at every step must still not hold a request for minutes.
    try:
        await asyncio.wait_for(asyncio.to_thread(_deliver, s, msg), timeout=s.smtp_timeout_seconds * 2)
    except TimeoutError:
        raise MailFailed(f"{s.smtp_host} did not finish within {s.smtp_timeout_seconds * 2:.0f}s") from None


def _main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m app.services.mailer you@example.com", file=sys.stderr)
        return 2
    s = get_settings()
    if not s.email_configured:
        print("SMTP is not configured: set SMTP_HOST and SMTP_FROM.", file=sys.stderr)
        return 1
    print(f"Sending a test message to {argv[0]} through {s.smtp_host}:{s.smtp_port} ...")
    try:
        asyncio.run(
            send(
                argv[0],
                "DocConnect test email",
                "If you can read this, DocConnect can send email.\n\nNo action is needed.",
            )
        )
    except MailFailed as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print("Sent. Check the inbox, and the spam folder if it is not there.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
