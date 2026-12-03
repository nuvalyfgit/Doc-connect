# Running DocConnect in Docker

One command brings up the whole stack: Postgres (with PostGIS), Redis, the FastAPI
backend and the Next.js frontend.

```bash
docker compose up -d --build
```

| What | Where |
|---|---|
| Frontend | http://localhost:3000 |
| API docs (Swagger) | http://localhost:8000/docs |
| Health | http://localhost:8000/api/health |
| Postgres | `localhost:5432` — `docconnect` / `docconnect` / db `docconnect` |
| Redis | `localhost:6379` |

All ports bind to `127.0.0.1` only, so nothing is exposed to your network.

The browser only ever talks to `localhost:3000`. Next.js proxies `/api/*` to the
`backend` service, so auth cookies stay first-party — the same arrangement as production.

## Demo data

The seeder is a **separate one-off**, never part of a start command, because
`app/seed.py` calls `drop_all()` (see task `P0-01`). It wipes and recreates everything:

```bash
docker compose --profile seed run --rm seed
```

Accounts, all with password `Demo@1234`:

| Portal | Email | URL |
|---|---|---|
| Patient | `patient@docconnect.dev` | /login |
| Doctor | `doctor@docconnect.dev` | /doctor/login |
| Clinic admin | `clinic@docconnect.dev` | /admin/login |
| Platform admin | `admin@docconnect.dev` | /admin/login |

Also worth a look: `/tv/1`, `/checkin/1`, `/poster/1`, `/dr/kavya-rao`.

New sign-ups prove their email with a 6-digit code before the account exists. Locally,
with no `SMTP_*` in `.env`, the code is shown on the sign-up screen ("Test mode") instead
of being emailed. Fill in the Email section of `.env` and restart the backend
(`docker compose up -d backend`) to send real email, then check it with:

```bash
npm run email:test -- you@example.com
```

Mobile-number sign-in is switched off until an SMS provider is set up.

The demo doctor's live queue runs 8 AM – 10 PM India time and is built around the day it
was seeded, so re-seed to get a full queue "today".

## Tests

```bash
docker compose --profile test run --rm test
```

Currently **8 pass, 2 fail** — both failures are stale tests, tracked as `P0-21`.

## One place to run things from

`package.json` at the repo root is a task runner — nothing more. It declares no
dependencies and is not an npm workspace, so `npm install` there installs nothing and
creates no root `node_modules`. Every script delegates to `docker compose`, which means
the toolchain lives in the images: **you do not need Python, ruff, mypy, alembic or even
Node's packages installed on your machine.**

```bash
npm run              # list every script

npm run dev          # build and start the whole stack
npm run stop         # stop, keep data
npm run reset        # wipe the database and start fresh
npm run seed         # load demo data
npm run logs         # follow everything  (logs:api, logs:worker for one)
npm run ps           # what is running

npm test             # backend + frontend tests
npm run test:critical  # the 45 tests that gate a deploy (~2 min)

npm run lint         # ruff + eslint
npm run typecheck    # mypy + tsc
npm run format       # ruff format + eslint --fix

npm run db:deploy    # exactly what a deploy runs: migrate, then ensure an admin exists
npm run migrate      # alembic upgrade head on its own
npm run migrate:new -- "add a thing"   # autogenerate a revision into backend/db/migrations
npm run migrate:check # do the models and the migrations still agree?
npm run db           # psql shell

npm run admin:ensure # create the platform admin only if there is none (idempotent)
npm run admin:create -- --email you@example.com --name "Your Name"   # add one on purpose

npm run verify       # every check CI runs, reporting each one
npm run check        # the same, chained, stopping at the first failure
```

`npm run verify` is the one to reach for before pushing:

```
▸ seeder not in a start command ... ok (0.2s)
▸ doc links resolve ... ok (0.1s)
▸ compose: dev ... ok (0.2s)
▸ backend lint (ruff) ... ok (0.4s)
▸ backend format (ruff) ... ok (0.4s)
▸ backend types (mypy) ... ok (2.5s)
▸ migrations match models ... ok (1.7s)
▸ frontend lint (eslint) ... ok (4.2s)
▸ frontend types (tsc) ... ok (4.1s)
▸ frontend tests (vitest) ... ok (1.6s)
▸ backend tests (pytest) ... ok (407.6s)

All 11 checks passed.
```

It runs every independent check even after one fails, so a single run tells you
everything that is wrong. `npm run check` chains them instead and stops at the first
failure, which is what you want while fixing one thing.

### Why there is only one node_modules

There is exactly one `package.json` with dependencies — `frontend/package.json` — and
therefore one `node_modules`. The backend is pure Python: `pip` and
`requirements.txt`, no Node at all.

That one `node_modules` lives **inside the frontend image**, not on your disk.
`docker-compose.yml` mounts an anonymous volume over `/app/node_modules` so the bind
mount of your source cannot shadow it, which is why `frontend/node_modules` on the host
is an empty directory. Nothing is duplicated, and there is nothing to merge.

The root `package.json` is deliberately *not* an npm workspace. Workspaces would hoist
`frontend/node_modules` up to the root — but there is only one package, so there is
nothing to hoist, and it would mean moving the frontend Docker build context from
`./frontend` to the whole repo so the build could see the root lockfile. That is real
risk against a verified deployment for no gain.

## Everyday commands (raw docker)

```bash
docker compose logs -f backend          # follow the API
docker compose logs -f frontend
docker compose restart backend
docker compose exec backend bash        # shell in the API container
docker compose exec postgres psql -U docconnect -d docconnect

docker compose down                     # stop, keep data
docker compose down -v                  # stop and wipe the database + uploads
```

Both app containers hot-reload: `backend/` and `frontend/` are bind-mounted, so edits on
your machine apply immediately. `node_modules` and `.next` stay inside the frontend image
so the mount doesn't shadow them.

## Checking the production build

While the dev stack is running, build into a **separate** output directory. The dev
server holds `.next`, and sharing it with a build produces a misleading
`<Html> should not be imported outside of pages/_document` error on `/404`:

```bash
docker compose exec -e NODE_ENV=production -e NEXT_DIST_DIR=.next-prodcheck frontend npx next build
```

`next.config.ts` reads `NEXT_DIST_DIR` for exactly this reason. Vercel builds from a
clean checkout, so it is unaffected either way.

## Running the real production stack locally

`docker-compose.dokploy.yml` is the actual production stack — compiled images, no source
mounts, no dev flags — and it runs locally as well as it runs on Dokploy. This is how the
deployment was verified before it ever reached a server.

```bash
cp .env.example .env
# fill in PUBLIC_URL, JWT_SECRET, POSTGRES_PASSWORD, REDIS_PASSWORD

# Dokploy creates this network itself; locally you create it once.
docker network create dokploy-network

docker compose -f docker-compose.dokploy.yml -p prodcheck up -d --build
```

Nothing is published to the host, exactly as in production, so reach it from inside the
network rather than from localhost:

```bash
docker run --rm --network dokploy-network curlimages/curl -s   -H 'Host: your-domain.com' http://prodcheck-frontend-1:3000/api/ready
```

Tear down with `docker compose -f docker-compose.dokploy.yml -p prodcheck down -v`.

The app refuses to start if any dev-only setting is still in place — a public signing
key, the OTP echo, insecure cookies. If it exits immediately, read the log: it lists
every problem at once with the fix for each.

Deployment guide: [dokploy.md](dokploy.md) · Integrations: [integrations.md](integrations.md).

## A note on changing POSTGRES_PASSWORD later

PostgreSQL bakes the password into its data directory when the volume is first created.
Editing `POSTGRES_PASSWORD` afterwards changes what the backend *sends*, not what the
database *expects*, so the backend simply stops being able to connect.

Locally, the fix is to discard the volume and let it be recreated:

```bash
docker compose down -v          # deletes the dev database and uploads
docker compose up -d
docker compose --profile seed run --rm seed
```

In production, do not do that. Change the password inside PostgreSQL instead:

```sql
ALTER USER docconnect WITH PASSWORD 'the-new-one';
```

...then update `.env` and the Dokploy Environment tab to match, and redeploy. The same
applies to `POSTGRES_USER` and `POSTGRES_DB`: set them before the first deploy or not
at all.

## Notes

- **Postgres extensions** `pg_trgm`, `unaccent` and `postgis` are created on first init by
  `backend/db/init/01-extensions.sql`, ready for tasks `P2-02` and `P3-11`.
- **Redis is running but unused by the app** — it's there for tasks `P1-13` (arq workers)
  and `P2-16` (slot holds).
- **Backend prod runs one worker on purpose.** The outbox and reminder loops live in the
  FastAPI lifespan, so a second worker double-delivers. Raise `--workers` only after
  task `P1-13` moves them out.
- **Uploads** go to a named volume. In real hosting the equivalent directory is ephemeral —
  task `P0-12` replaces it with S3.
- Two compose files, both at the repo root: `docker-compose.yml` for development and
  `docker-compose.dokploy.yml` for production. `backend/docker-compose.yml` and the old
  `docker-compose.prod.yml` overlay are gone (tasks `P1-04` and the Trash cleanup), so
  there is one obvious way to run each.
