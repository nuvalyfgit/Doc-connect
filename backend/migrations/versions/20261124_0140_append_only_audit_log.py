"""enforce append-only audit log and prescription history

Task P0-32. `AuditLog` is documented as append-only and `PrescriptionVersion` as
"never edited", but nothing stopped an UPDATE or a DELETE. For records whose whole
purpose is to be trustworthy after the fact, a convention in a docstring is not
enough — anyone with the application's own credentials could rewrite history, which is
exactly the scenario an audit log exists to rule out.

A trigger is used rather than revoking grants because the application owns these tables;
revoking would need a second database role, which belongs with task P0-24.

Retention (task P4-02) will eventually need to delete rows that have aged out. That is
deliberately made awkward: a purge job must disable the trigger explicitly inside its
transaction, so deleting audit history is always a conscious act.

    BEGIN;
    ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only;
    DELETE FROM audit_log WHERE at < now() - interval '7 years';
    ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only;
    COMMIT;

PostgreSQL only. SQLite is used by the test suite, which is single-threaded and
throwaway.

Revision ID: 9f3e2c81d47a
Revises: b276d1915132
Create Date: 2026-11-24 01:40:00+05:30
"""

from typing import Sequence, Union

from alembic import op

revision: str = "9f3e2c81d47a"
down_revision: Union[str, None] = "b276d1915132"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APPEND_ONLY_TABLES = ("audit_log", "prescription_versions")

_FUNCTION = """
CREATE OR REPLACE FUNCTION docconnect_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'append-only table: % on %.% is not allowed',
        TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME
        USING HINT = 'This table is an immutable record. Add a new row; do not change history.';
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(_FUNCTION)
    for table in APPEND_ONLY_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_append_only
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION docconnect_append_only();
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS docconnect_append_only()")
