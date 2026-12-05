"""desk members

Front-desk staff (product review 4.1): a doctor invites a receptionist by email; the row
holds the invitation (hash of the token only) and, once accepted, the link between the
receptionist's account and the doctor. Revoking keeps the row. The new `receptionist`
role needs no change to `users.role`: roles are stored as plain strings (length 20).
A new, empty table touches no existing row; downgrade drops it.

Revision ID: 8d3f6a1c9b52
Revises: 5c1e9a7b2d40
Create Date: 2026-12-05 15:00:00.000000+05:30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8d3f6a1c9b52'
down_revision: Union[str, None] = '5c1e9a7b2d40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'desk_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('doctor_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('token_hash', sa.String(length=64), nullable=True),
        sa.Column('invited_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('accepted_at', sa.DateTime(), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['doctor_id'], ['doctors.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    with op.batch_alter_table('desk_members', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_desk_members_doctor_id'), ['doctor_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_desk_members_email'), ['email'], unique=False)
        batch_op.create_index(batch_op.f('ix_desk_members_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('desk_members', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_desk_members_user_id'))
        batch_op.drop_index(batch_op.f('ix_desk_members_email'))
        batch_op.drop_index(batch_op.f('ix_desk_members_doctor_id'))
    op.drop_table('desk_members')
