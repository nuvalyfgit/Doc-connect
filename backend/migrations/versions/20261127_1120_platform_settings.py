"""platform settings table

Business settings an administrator changes from the admin panel instead of `.env`:
today the marketplace commission rate, plus the payment settings that the payments work
will read when it lands.

The table holds *overrides only*. A key with no row falls back to the default in
`app.services.platform_settings.REGISTRY`, which for the commission rate is
`MARKETPLACE_COMMISSION_PCT` from the environment. So this migration deliberately
inserts nothing: an empty table means every deployment keeps behaving exactly as it did
before the table existed, and the first row appears when somebody actually changes
something. Seeding the current value instead would freeze whatever `.env` happened to
say at migration time and quietly ignore the variable from then on.

No index beyond the primary key: the registry has four entries and will have tens, not
thousands. The key *is* the lookup.

Revision ID: 3a7d04f6b215
Revises: c47b11e9a2d8
Create Date: 2026-11-27 11:20:00.000000+05:30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "3a7d04f6b215"
down_revision: Union[str, None] = "c47b11e9a2d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        # Text for every type; the registry parses and range-checks on read. One column
        # keeps this table and its migrations trivial, and a stored value that somehow
        # falls outside its bounds is logged and ignored rather than charged.
        sa.Column("value", sa.String(length=255), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        # SET NULL rather than CASCADE: if the administrator who last changed the
        # commission rate is deleted, the rate must not vanish with them. The full
        # history of who changed what is in audit_log, which is append-only.
        sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    # Dropping this restores the environment variable as the live commission rate, which
    # may not be the rate currently being charged. Read the values out first.
    op.drop_table("platform_settings")
