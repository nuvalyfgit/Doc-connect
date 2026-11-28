"""repair prescription status/version defaults

Task P0-11. Hand-written: autogenerate cannot see data, and the damage here is in
rows, not in the schema alone.

What went wrong
---------------
`app/db.py` carried an ad-hoc "add missing columns" shim that ran on every boot. For
the prescriptions table it added:

    status  VARCHAR(10) DEFAULT 'final'
    version INTEGER     DEFAULT 1

The model's defaults are the opposite — `status='draft'`, `version=0` — and are
Python-side, so the column should carry no server default at all.

Two consequences on any database that went through the shim:

1. The column kept a *server* default with the wrong value, so any INSERT that did not
   name `status` produced 'final' instead of 'draft'.
2. Existing rows were stamped 'final' / 1 wholesale.

'final' means "shared with the patient". So a prescription the doctor had only drafted
could be shown to the patient as a released prescription — a clinical-safety problem,
not a cosmetic one.

How a genuinely shared prescription is identified
-------------------------------------------------
`share_prescription()` always freezes an immutable row into `prescription_versions` in
the same transaction as the status change. So:

    a prescription is really shared  <=>  it has at least one prescription_versions row

Anything marked 'final' with no frozen version was never released, and is returned to
draft. Prescriptions that *do* have a frozen version are left exactly as they are.

Revision ID: 7c1a4f2b9e03
Revises: dd324dd3b0c0
Create Date: 2026-11-24 01:07:00+05:30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "7c1a4f2b9e03"
down_revision: Union[str, None] = "dd324dd3b0c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Never released: marked final but with no frozen version to point at.
_UNSHARED = """
    status = 'final'
    AND NOT EXISTS (
        SELECT 1 FROM prescription_versions pv
        WHERE pv.prescription_id = prescriptions.id
    )
"""


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Drop the wrong server defaults. The model owns these values in Python, so the
    #    column should have no server default. DROP DEFAULT on a column that has none
    #    is a no-op in PostgreSQL, which makes this safe on a database built by the
    #    baseline migration rather than by the old shim.
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE prescriptions ALTER COLUMN status DROP DEFAULT")
        op.execute("ALTER TABLE prescriptions ALTER COLUMN version DROP DEFAULT")

    # 2. Report before repairing, so the operator sees the blast radius in the deploy log.
    affected = bind.execute(
        sa.text(f"SELECT COUNT(*) FROM prescriptions WHERE {_UNSHARED}")
    ).scalar_one()
    print(
        f"[P0-11] prescriptions wrongly marked final (never shared): {affected} "
        "-> returning to draft"
    )

    # 3. Return them to draft. finalized_at is cleared too: it records when a
    #    prescription was released, and these never were.
    op.execute(
        f"UPDATE prescriptions SET status = 'draft', version = 0, finalized_at = NULL "
        f"WHERE {_UNSHARED}"
    )

    # 4. Safety net: no row may claim to be shared without a frozen version behind it.
    leftover = bind.execute(
        sa.text(f"SELECT COUNT(*) FROM prescriptions WHERE {_UNSHARED}")
    ).scalar_one()
    if leftover:
        raise RuntimeError(
            f"{leftover} prescription(s) still marked final with no frozen version; "
            "the repair did not take effect."
        )


def downgrade() -> None:
    """Deliberately not reversible.

    Re-stamping drafts as 'final' would republish prescriptions to patients that their
    doctor never released, which is the exact fault this migration exists to correct.
    The wrong server defaults are not restored either.
    """
    pass
