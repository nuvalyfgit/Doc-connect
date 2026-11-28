"""Business settings an administrator changes from the admin panel, not from `.env`.

The split this module exists to enforce:

  `.env`              facts about the deployment -- secrets, hostnames, which video
                      provider, whether this is production. Set by whoever runs the
                      servers, changed by a deploy, guarded by `startup_checks`.

  platform_settings   commercial decisions -- the commission rate today, the refund
                      window. Changed by whoever runs the *business*, from a screen,
                      with an audit entry. Needing a deploy to change a percentage is
                      a reason not to change it.

Clinical and safety behaviour deliberately stays on the `.env` side. A setting that
alters what happens in a consultation should not be editable by anyone holding a
database connection; it should go through review and show up in a deploy log. That is
also why this module has a closed registry rather than a free-form key/value store:
`set()` refuses a key it does not know, so a typo cannot quietly create a setting that
nothing reads, and every value is range-checked before it is stored.

Reads go to the database each time, uncached. A booking already runs several queries and
this is a primary-key lookup on a table of a handful of rows, so the cost is noise --
whereas a cache would mean an administrator changes the rate, sees the new number, and
the next booking still charges the old one. For money, being right matters more than
being fast. The amount is then frozen onto the appointment (`Appointment.commission`),
so a later change never rewrites history.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import PlatformSetting
from app.services.audit import audit

log = logging.getLogger("docconnect.settings")


class SettingError(ValueError):
    """A rejected write. The message is shown to the administrator."""


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    description: str
    # "percent" | "int". Decides the input control and the parser.
    kind: str
    default: Callable[[], Any]
    minimum: int
    maximum: int
    unit: str = ""
    # Empty when the setting is in force. Otherwise why it currently has no effect --
    # returned by the API and shown on the screen, so an inert control is never silently
    # inert. (The previous feature-flag registry made exactly that mistake.)
    inactive_reason: str = ""

    def parse(self, raw: str) -> int:
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            raise SettingError(f"{self.label} must be a whole number.") from None
        if not self.minimum <= value <= self.maximum:
            raise SettingError(f"{self.label} must be between {self.minimum} and {self.maximum}.")
        return value


_PAYMENTS_PENDING = "Takes effect once payments are enabled; nothing reads it yet."


REGISTRY: tuple[Setting, ...] = (
    Setting(
        key="marketplace_commission_pct",
        label="Marketplace commission",
        description=(
            "The platform's cut of a consultation fee, for bookings that came through "
            "our search. Bookings through a doctor's own link, walk-ins and clinic QR "
            "check-ins are always 0% and this does not apply to them. Changing it "
            "affects new bookings only -- the amount is fixed onto each appointment "
            "when it is made."
        ),
        kind="percent",
        # The environment variable becomes the starting value rather than the live one,
        # so an untouched deployment behaves exactly as it did before this table existed.
        default=lambda: get_settings().marketplace_commission_pct,
        minimum=0,
        maximum=100,
        unit="%",
    ),
    Setting(
        key="refund_window_hours",
        label="Free cancellation window",
        description=(
            "How long before a visit a patient may cancel and be refunded in full. "
            "Cancelling later forfeits the fee. Doctor cancellations and doctor "
            "no-shows are always refunded regardless of this."
        ),
        kind="int",
        default=lambda: 24,
        minimum=0,
        maximum=24 * 14,
        unit="hours",
        inactive_reason=_PAYMENTS_PENDING,
    ),
    Setting(
        key="no_show_deposit_pct",
        label="No-show deposit",
        description=(
            "Refundable deposit taken at booking, as a percentage of the consultation "
            "fee, returned when the patient attends. 0 disables deposits."
        ),
        kind="percent",
        default=lambda: 0,
        minimum=0,
        maximum=100,
        unit="%",
        inactive_reason=_PAYMENTS_PENDING,
    ),
    Setting(
        key="payout_hold_days",
        label="Payout hold",
        description=(
            "How long a consultation fee is held before it is settled to the doctor, "
            "counted from the visit. The buffer exists to cover refunds and disputes."
        ),
        kind="int",
        default=lambda: 7,
        minimum=0,
        maximum=90,
        unit="days",
        inactive_reason=_PAYMENTS_PENDING,
    ),
)

BY_KEY: dict[str, Setting] = {s.key: s for s in REGISTRY}


def _value_of(spec: Setting, row: PlatformSetting | None) -> int:
    """One row's value, or the registry default when there is no row or a bad one."""
    if row is None:
        return int(spec.default())
    try:
        return spec.parse(row.value)
    except SettingError:
        # Out of bounds means the row was edited outside the application. Fall back
        # rather than report (or charge) an absurd number.
        log.error("stored platform setting %s=%r is invalid; using the default", spec.key, row.value)
        return int(spec.default())


async def get_int(db: AsyncSession, key: str) -> int:
    """The live value, or the registry default when no row has been written.

    An unknown key is a programming error, not a configuration one, so it raises rather
    than returning a plausible-looking zero.
    """
    spec = BY_KEY.get(key)
    if spec is None:
        raise KeyError(f"unknown platform setting {key!r}")
    return _value_of(spec, await db.get(PlatformSetting, key))


async def set_int(db: AsyncSession, key: str, raw: str | int, actor_user_id: int | None) -> int:
    """Validate, store and audit one setting. Returns the stored value.

    The caller commits. The audit entry is written in the same transaction, so a
    change exists if and only if its audit record does.
    """
    spec = BY_KEY.get(key)
    if spec is None:
        raise SettingError(f"{key!r} is not a platform setting.")

    value = spec.parse(str(raw))
    before = await get_int(db, key)

    row = await db.get(PlatformSetting, key)
    if row is None:
        db.add(PlatformSetting(key=key, value=str(value), updated_by_user_id=actor_user_id))
    else:
        row.value = str(value)
        row.updated_by_user_id = actor_user_id

    # `before` and `after` both recorded: without the old value the trail cannot answer
    # "what was the rate in March?", which is the question it exists for.
    await audit(
        db,
        actor_user_id,
        "platform_setting.changed",
        "platform_setting",
        key,
        {"before": before, "after": value, "unit": spec.unit},
    )
    return value


async def snapshot(db: AsyncSession) -> list[dict]:
    """Every setting with its live value, for the admin screen.

    One query for the lot. Reading each key individually would be four round trips to
    render four cards, and that pattern is how an admin screen quietly becomes the
    slowest page in the application.
    """
    rows = {
        r.key: r
        for r in (await db.scalars(select(PlatformSetting))).all()
        # Keys retired from the registry are ignored rather than shown.
        if r.key in BY_KEY
    }
    out = []
    for spec in REGISTRY:
        row = rows.get(spec.key)
        out.append(
            {
                "key": spec.key,
                "label": spec.label,
                "description": spec.description,
                "kind": spec.kind,
                "unit": spec.unit,
                "value": _value_of(spec, row),
                "default": int(spec.default()),
                "min": spec.minimum,
                "max": spec.maximum,
                "active": not spec.inactive_reason,
                "inactive_reason": spec.inactive_reason or None,
                # None means "never changed; this is the default".
                "updated_at": row.updated_at.isoformat() if row else None,
                "updated_by_user_id": row.updated_by_user_id if row else None,
            }
        )
    return out
