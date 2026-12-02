# backend/db — everything the database needs

One folder, so there is no hunting for "where does the schema come from". Nothing in here
is imported by the application at runtime; it is all deploy-time.

```
db/
├── deploy.sh        the one command a deploy runs: migrate, then ensure an admin exists
├── alembic.ini      migration tool config (paths are relative to this file)
├── init/            runs ONCE, on a brand-new PostgreSQL volume only
│   └── 01-extensions.sql
└── migrations/
    ├── env.py       reads the database URL from app.config, so it cannot disagree
    └── versions/    the schema's only source of truth — 9 revisions
```

## What runs when

| When | What | Can it fail the deploy? |
|---|---|---|
| Fresh PostgreSQL volume, first boot ever | `init/01-extensions.sql` | yes — the container will not start |
| Every deploy, before uvicorn | `deploy.sh` → `alembic upgrade head` | **yes, deliberately** |
| Every deploy, before uvicorn | `deploy.sh` → `create_admin --ensure` | **no, deliberately** |
| Every deploy, in CI before deploying | the gate in `.github/workflows/deploy.yml` | yes — and this is where you want failures |

`init/` is mounted at `/docker-entrypoint-initdb.d` by both compose files. The official
PostgreSQL image runs that directory only when it initialises a new data directory, so
editing a file in there does nothing to a database that already exists — the trigram
migration creates `pg_trgm` itself for exactly that reason. Treat `init/` as a
convenience for new environments, never as a place to change a live database.

## Why `alembic` works without `-c`

`alembic.ini` is in here rather than in `backend/`, so a bare `alembic upgrade head`
would not find it. `ALEMBIC_CONFIG=db/alembic.ini` is set in `backend/Dockerfile` and in
the two workflows that run Alembic on the GitHub runner; Alembic's CLI uses that variable
as the default for `-c`. That keeps every existing call site — compose, CI, the npm
scripts — working unchanged.

If you see `No config file 'alembic.ini' found`, that variable is missing from wherever
you are running. From `backend/`, `alembic -c db/alembic.ini upgrade head` always works.

## Changing the schema

Editing `app/models.py` does **not** create a migration. Run:

```bash
npm run migrate:new -- "what you changed"
```

then read the generated file before committing it. Autogenerate is reliable for columns
and indexes and unreliable for renames — it emits a drop plus an add, which silently
destroys that column's data.

If you forget, `alembic check` fails in the deploy gate and the deploy is blocked, so a
model change cannot ship without its migration.

## Recovering

```bash
npm run migrate:status     # which revision this database is on
npm run migrate:history    # the full chain
npm run migrate:down       # back out the most recent revision
```

There is no automated backup yet (task P0-23, blocked on cloud account access), so take a
`pg_dump` by hand before any migration that drops or alters a column. Migrations are
reversible in *structure* — `downgrade` runs — but a reversed `DROP COLUMN` gives the
column back empty.
