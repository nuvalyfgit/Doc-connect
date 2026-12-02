"""Create an administrator account from the command line.

`app.seed` calls `drop_all()`, so it must never run in a real environment. That makes
this the only way to create the first administrator on a fresh database.

    python -m app.create_admin --email ops@example.com --name "Ops Lead"

A clinic administrator also needs the clinic they manage:

    python -m app.create_admin --email desk@clinic.example --name "Front Desk" \
        --role clinic_admin --clinic-id 3

The password is read from DOCCONNECT_ADMIN_PASSWORD, or prompted for if that is unset.
It is deliberately *not* a command-line argument: argv leaks into shell history, `ps`
output and container inspect data.

Creating an administrator is recorded in the audit log, like every other account
decision. Run order on a fresh deploy: start the app once so the schema exists
(`AUTO_CREATE_TABLES`, or `alembic upgrade head` once migrations land), then run this.
"""

import argparse
import asyncio
import getpass
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, inspect, select

from app.db import SessionLocal, engine
from app.models import Clinic, Role, User
from app.security import hash_password
from app.services.audit import audit
from app.services.passwords import WeakPassword, check_strength

# The exact validator app.schemas.LoginIn uses. Anything this accepts can sign in; a
# looser check here would happily create an administrator who is then refused at login.
_EMAIL = TypeAdapter(EmailStr)

ADMIN_ROLES = {"super_admin": Role.super_admin, "clinic_admin": Role.clinic_admin}


class Problem(Exception):
    """Something the operator needs to fix. Printed without a traceback."""


def check_password(pw: str) -> None:
    """Delegates to app.services.passwords so the CLI and the API cannot drift apart
    (task P0-16). Administrators get the stricter staff rules."""
    try:
        check_strength(pw, staff=True)
    except WeakPassword as e:
        raise Problem(str(e)) from None


def bootstrap_value(env_name: str, settings_field: str) -> str:
    """One of the DOCCONNECT_ADMIN_* values, from the environment or from `.env`.

    os.environ is checked first so a one-off

        DOCCONNECT_ADMIN_PASSWORD='...' python -m app.create_admin

    always beats whatever is in the file. The fallback goes through `Settings`, which is
    what reads the repo-root `.env`, so the value works the same inside Docker (where
    Compose injects it) and outside it (where only the file exists).
    """
    from app.config import get_settings

    return os.environ.get(env_name) or getattr(get_settings(), settings_field, "") or ""


def resolve_identity(email: str | None, name: str | None) -> tuple[str, str]:
    """The address and name to create, from the arguments or from `.env`.

    Separate from `main` so these messages can be tested directly: `main` wraps its work
    in `asyncio.run`, which cannot be called from inside a running loop, and this
    project's test suite runs in one.
    """
    email = email or bootstrap_value("DOCCONNECT_ADMIN_EMAIL", "admin_bootstrap_email")
    name = name or bootstrap_value("DOCCONNECT_ADMIN_NAME", "admin_bootstrap_name")
    if not email:
        raise Problem("No address to create. Pass --email, or set DOCCONNECT_ADMIN_EMAIL in .env")
    if not name:
        raise Problem("No name to create. Pass --name, or set DOCCONNECT_ADMIN_NAME in .env")
    return email, name


def read_password() -> str:
    """From the environment or `.env` for non-interactive use, otherwise prompt twice."""
    pw = bootstrap_value("DOCCONNECT_ADMIN_PASSWORD", "admin_bootstrap_password")
    if pw:
        check_password(pw)
        return pw
    if not sys.stdin.isatty():
        raise Problem("No TTY to prompt on. Set DOCCONNECT_ADMIN_PASSWORD and run again.")
    pw = getpass.getpass("Password: ")
    check_password(pw)
    if pw != getpass.getpass("Confirm password: "):
        raise Problem("The two passwords don't match.")
    return pw


def _schema_ready(conn) -> bool:
    """Runs via run_sync, so it must be a plain function — an async def here would
    return an (always truthy) coroutine and silently skip the check."""
    return inspect(conn).has_table(User.__tablename__)


async def create_admin(email: str, name: str, role_name: str, clinic_id: int | None) -> int:
    role = ADMIN_ROLES[role_name]
    email = email.strip().lower()
    name = name.strip()
    try:
        _EMAIL.validate_python(email)
    except ValidationError as e:
        reason = e.errors()[0].get("msg", "invalid address")
        raise Problem(f"{email!r} is not an address that can sign in: {reason}") from None
    if len(name) < 2:
        raise Problem("Give the person's full name.")
    if role is Role.clinic_admin and clinic_id is None:
        raise Problem("A clinic_admin needs --clinic-id (the clinic they manage).")
    if role is Role.super_admin and clinic_id is not None:
        raise Problem("A super_admin sees every clinic, so --clinic-id doesn't apply.")

    password = read_password()

    async with engine.begin() as conn:
        if not await conn.run_sync(_schema_ready):
            raise Problem(
                "The database has no tables yet. Start the app once (or run migrations) "
                "so the schema exists, then run this again."
            )

    async with SessionLocal() as db:
        if await db.scalar(select(User.id).where(func.lower(User.email) == email)):
            raise Problem(
                f"An account already exists for {email}. "
                "Use a different address — this command never changes an existing account."
            )
        if clinic_id is not None and not await db.get(Clinic, clinic_id):
            raise Problem(f"No clinic with id {clinic_id}.")

        existing_supers = await db.scalar(select(func.count(User.id)).where(User.role == Role.super_admin))

        user = User(
            email=email,
            full_name=name,
            password_hash=hash_password(password),
            role=role,
            is_active=True,
            clinic_id=clinic_id,
        )
        db.add(user)
        await db.flush()
        # Account decisions belong in the audit log. No actor: this ran on the host.
        await audit(
            db,
            None,
            "admin.bootstrap",
            "user",
            user.id,
            {
                "email": email,
                "role": role.value,
                "clinic_id": clinic_id,
                "first_super_admin": role is Role.super_admin and not existing_supers,
            },
        )
        await db.commit()

        print(f"Created {role.value} #{user.id}: {name} <{email}>")
        if role is Role.super_admin and not existing_supers:
            print("This is the first platform administrator on this database.")
        print("Sign in at /admin/login")
        return user.id


async def ensure_admin() -> int:
    """Create the first platform administrator if the database has none. Idempotent.

    This is what `db/deploy.sh` runs after `alembic upgrade head`, so a database with no
    administrator -- a first deploy, a new environment, a restored backup, a rebuilt
    volume -- comes up with a way in and no manual step. Every deploy after that finds
    the account and does nothing.

    Three rules, each of which exists because the alternative bites:

    1. It NEVER touches an existing account. Changing DOCCONNECT_ADMIN_PASSWORD does not
       reset the password -- if it did, anybody who can read the deployment platform's
       environment tab could take the most privileged account on the platform by editing
       a variable and redeploying. Rotate it from the admin panel instead.

    2. It skips as soon as ANY super_admin exists, not just one matching this address.
       The job is "guarantee a way in", so editing the address in `.env` must not quietly
       accumulate a second administrator on the next deploy; `python -m app.create_admin
       --email ...` is the explicit way to add one. A deactivated administrator also
       counts: deactivating is deliberate, and silently restoring access would be worse
       than locking yourself out of a server you can still get a shell on.

    3. It NEVER fails. The caller chains it before uvicorn with `&&`, so a non-zero exit
       here would stop the API serving -- exactly the trap of task P1-34, where refusing
       to boot over a leftover variable turned a forgotten line into a 3am outage. A
       missing, weak or unusable password logs an error and leaves the platform running
       for patients and doctors; the deploy gate in `.github/workflows/deploy.yml` is
       where a broken bootstrap is supposed to be caught, because that can fail safely.
    """
    email = bootstrap_value("DOCCONNECT_ADMIN_EMAIL", "admin_bootstrap_email")
    name = bootstrap_value("DOCCONNECT_ADMIN_NAME", "admin_bootstrap_name")
    password = bootstrap_value("DOCCONNECT_ADMIN_PASSWORD", "admin_bootstrap_password")

    if not any((email, name, password)):
        print("ensure-admin: no DOCCONNECT_ADMIN_* configured; nothing to do")
        return 0

    missing = [
        var
        for var, value in (
            ("DOCCONNECT_ADMIN_EMAIL", email),
            ("DOCCONNECT_ADMIN_NAME", name),
            ("DOCCONNECT_ADMIN_PASSWORD", password),
        )
        if not value
    ]
    if missing:
        print(
            f"ensure-admin: ERROR {', '.join(missing)} not set, so no administrator can be "
            "created. The platform is serving; set them and redeploy.",
            file=sys.stderr,
        )
        return 0

    try:
        async with engine.begin() as conn:
            if not await conn.run_sync(_schema_ready):
                print(
                    "ensure-admin: ERROR the database has no tables. Migrations should have "
                    "run before this; check the deploy log above.",
                    file=sys.stderr,
                )
                return 0

        async with SessionLocal() as db:
            existing = await db.scalar(
                select(User.email).where(User.role == Role.super_admin).order_by(User.id).limit(1)
            )
        if existing:
            print(f"ensure-admin: a platform administrator already exists ({existing}); unchanged")
            return 0

        await create_admin(email, name, "super_admin", None)
        print("ensure-admin: created the first platform administrator")
        return 0
    except Problem as e:
        print(f"ensure-admin: ERROR {e}", file=sys.stderr)
        return 0
    except Exception as e:  # rule 3 above: never fail the deploy, whatever happened
        print(f"ensure-admin: ERROR unexpected {type(e).__name__}: {e}", file=sys.stderr)
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m app.create_admin",
        description="Create a platform or clinic administrator.",
        epilog=(
            "Every value may come from .env instead: DOCCONNECT_ADMIN_EMAIL, "
            "DOCCONNECT_ADMIN_NAME, DOCCONNECT_ADMIN_PASSWORD. With those set this takes "
            "no arguments. The password is never a command-line option: argv leaks into "
            "shell history, `ps` output and `docker inspect`."
        ),
    )
    # Not required: both fall back to DOCCONNECT_ADMIN_EMAIL / _NAME in `.env`, so the
    # whole bootstrap can be configured in one place and run with no arguments at all.
    ap.add_argument("--email", default=None, help="sign-in address (or DOCCONNECT_ADMIN_EMAIL)")
    ap.add_argument("--name", default=None, help="full name (or DOCCONNECT_ADMIN_NAME)")
    ap.add_argument(
        "--role",
        default="super_admin",
        choices=sorted(ADMIN_ROLES),
        help="default: super_admin",
    )
    ap.add_argument("--clinic-id", type=int, default=None, help="required for a clinic_admin")
    ap.add_argument(
        "--ensure",
        action="store_true",
        help="create the first administrator only if the database has none, and never "
        "fail: for running on every deploy (see db/deploy.sh)",
    )
    args = ap.parse_args(argv)

    async def run() -> int:
        try:
            # Before resolve_identity, which raises when a value is missing. --ensure
            # reports that itself and still exits 0, because it runs ahead of uvicorn.
            if args.ensure:
                return await ensure_admin()
            email, name = resolve_identity(args.email, args.name)
            await create_admin(email, name, args.role, args.clinic_id)
            return 0
        except Problem as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        finally:
            await engine.dispose()

    return asyncio.run(run())


if __name__ == "__main__":
    raise SystemExit(main())
