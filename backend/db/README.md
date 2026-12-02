# backend/db — everything the database needs

One folder, so there is no hunting for "where does the schema come from". Nothing in here
is imported by the application at runtime; it is all deploy-time.

```
db/
├── deploy.sh        the one command a deploy runs: migrate, then ensure an admin exists
├── backup.sh        nightly pg_dump into the `backups` volume (the db-backup service)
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
| Every night at `BACKUP_AT` (02:30 IST) | `backup.sh` in the `db-backup` service | no — it is a separate service |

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

Migrations are reversible in *structure* — `downgrade` runs — but a reversed
`DROP COLUMN` gives the column back empty. For data, you need a backup.

## Backups

The `db-backup` service runs `backup.sh` and writes a compressed `pg_dump` to the
`backups` volume every night at `BACKUP_AT` (default `02:30`, in `TIMEZONE`), keeping
about `BACKUP_KEEP_DAYS` (default 14) days of copies. A dump is written under a
temporary name and renamed only once it is complete, so a half-written file is never
mistaken for a good one, and old copies are pruned only after a dump has succeeded.

**Take one by hand before any deploy whose migration drops or changes a column:**

```bash
docker compose exec db-backup sh /db/backup.sh now
docker compose exec db-backup ls -lh /backups
```

(On Dokploy, run these in the `db-backup` service's **Terminal** tab, without the
`docker compose exec db-backup` prefix.)

### Restoring

Restore into a **scratch** database first and look at it. Restoring over the live one is
the last step, not the first.

Replace `docconnect-YYYYMMDD-HHMMSS.dump` with a real file name from `ls /backups`. The
single quotes matter: they make `$PGDATABASE` expand inside the container, where it is
set, rather than on your machine, where it is not.

```bash
# 1. restore into a scratch database
docker compose exec db-backup sh -c 'createdb docconnect_restore && pg_restore --no-owner --dbname=docconnect_restore /backups/docconnect-YYYYMMDD-HHMMSS.dump'

# 2. check it, e.g. row counts
docker compose exec db-backup psql -d docconnect_restore -c 'SELECT count(*) FROM users'

# 3. only then, over the live database: stop the backend and worker first
docker compose stop backend worker
docker compose exec db-backup sh -c 'pg_restore --clean --if-exists --no-owner --dbname="$PGDATABASE" /backups/docconnect-YYYYMMDD-HHMMSS.dump'
docker compose start backend worker

# 4. drop the scratch copy
docker compose exec db-backup dropdb docconnect_restore
```

### What this does not cover yet

The `backups` volume is on the **same server** as the database. It covers a bad migration,
a deleted table or a corrupted database, and **not** losing the server itself. Copying
`/backups` off the server is the remaining step, and it needs a destination you choose:
another server over `scp` or `rsync`, any object store, or Dokploy's own volume backups.
The managed database in task P0-23 replaces all of this with point-in-time recovery once
the cloud account is available.
