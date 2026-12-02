"""trigram indexes for doctor search

Task P2-02. Search matches with `LOWER(col) LIKE '%word%'` so that a patient typing
"derma" or "indiranagar" finds something. A leading wildcard makes a B-tree index
useless — PostgreSQL has to read every row and test the pattern.

`pg_trgm` is the index type that can answer a pattern with a wildcard at both ends. It
splits text into three-character sequences and indexes those, so `%derma%` becomes a
lookup rather than a scan. The extension is already created by
`docker/postgres/init/01-extensions.sql` and by the baseline for new databases; this
adds the indexes that use it.

These are expression indexes, matching exactly what the query computes:
`LOWER(full_name)`, not `full_name`. An index on the bare column would not be used,
which is a quiet way to add four indexes that do nothing.

Built with CONCURRENTLY for the same reason as the composite indexes — a plain
CREATE INDEX locks writes, and `users` is on the sign-in path. PostgreSQL only: SQLite
has no trigram index and the test database is small enough not to care.

Revision ID: c47b11e9a2d8
Revises: fca3a9f0a4a7
Create Date: 2026-11-27 05:50:00+05:30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c47b11e9a2d8"
down_revision: Union[str, None] = "fca3a9f0a4a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# CONCURRENTLY needs AUTOCOMMIT; see the composite-index migration (fd98e50d300c) for
# why that is `autocommit_block()` and not a raw COMMIT.

# (index name, table, indexed expression)
INDEXES: tuple[tuple[str, str, str], ...] = (
    # A doctor's name carries the most relevance weight, so it is the most-searched.
    ("ix_users_name_trgm", "users", "lower(full_name) gin_trgm_ops"),
    # The specialty name and its symptom keywords are matched as one string, which is
    # how "tooth pain" reaches a Dentist. The index has to match that concatenation.
    (
        "ix_specialties_search_trgm",
        "specialties",
        "lower(name || ' ' || keywords) gin_trgm_ops",
    ),
    ("ix_clinics_name_trgm", "clinics", "lower(name) gin_trgm_ops"),
    # Localities are how people actually search in Indian cities — "Baner", "Indiranagar".
    ("ix_clinics_locality_trgm", "clinics", "lower(locality) gin_trgm_ops"),
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    installed = bind.execute(
        sa.text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")
    ).scalar()
    if not installed:
        # Try to create it. This succeeds wherever the migration role owns the database
        # (local Docker, and most managed PostgreSQL, which ships pg_trgm as a trusted
        # extension). Where it does not, say exactly what is missing rather than failing
        # later with a bare "operator class gin_trgm_ops does not exist".
        try:
            bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            print("[P2-02] created the pg_trgm extension")
        except Exception as e:
            raise RuntimeError(
                "pg_trgm is not installed and could not be created, so the doctor search "
                "indexes cannot be built. Run `CREATE EXTENSION pg_trgm;` as a superuser "
                f"(managed PostgreSQL usually offers it in the dashboard), then re-run "
                f"this migration. Underlying error: {e}"
            ) from e

    with op.get_context().autocommit_block():
        for name, table, expression in INDEXES:
            op.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} "
                f"ON {table} USING gin ({expression})"
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    with op.get_context().autocommit_block():
        for name, _table, _expression in reversed(INDEXES):
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
