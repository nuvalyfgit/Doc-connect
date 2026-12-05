"""prescription vitals

Vitals recorded at a visit (product review 3.6): blood pressure, pulse, temperature,
SpO2, breathing rate, weight, height, blood sugar. One nullable JSON column on
prescriptions, so they are drafted, shared, versioned and printed with the
prescription. Adding a nullable column touches no existing row; downgrade drops it.

Revision ID: 5c1e9a7b2d40
Revises: 337878cf4e24
Create Date: 2026-12-05 11:00:00.000000+05:30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5c1e9a7b2d40'
down_revision: Union[str, None] = '337878cf4e24'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('prescriptions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('vitals', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('prescriptions', schema=None) as batch_op:
        batch_op.drop_column('vitals')
