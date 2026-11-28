# Trash

Files that are no longer in use, kept here rather than deleted so nothing is lost.

Each entry says what it was and why it moved. Nothing in this folder is referenced by
the application, the Docker setup, CI, or the Dokploy deployment — moving them out was
verified by running the full test suite, both compose files and the CI gate afterwards.

**Safe to delete this whole folder** once you are comfortable. Everything in it is also
in git history at commit `48aec6f` if it was tracked.

---

## The Render + Vercel deployment path

Superseded by Dokploy. The app now deploys from `docker-compose.dokploy.yml`, which
runs the API, worker, PostgreSQL, Redis and frontend as one stack — Render needed the
database as a separate managed resource and Vercel hosted the frontend separately.

| File | What it was |
|---|---|
| `render.yaml` | Render blueprint: web service + worker + PostgreSQL |
| `DEPLOY.md` | Step-by-step Render + Vercel guide |

Both were kept current right up to this point (the worker service, the migration start
command and the fail-closed env vars are all in `render.yaml`), so they still work if
you ever want that path back. Restore with:

```bash
git mv Trash/render.yaml Trash/DEPLOY.md .
```

## The local "production-like" compose overlay

| File | What it was |
|---|---|
| `docker-compose.prod.yml` | An overlay on `docker-compose.yml` that switched both services to their production image targets, to check a prod build locally |
| `.env.docker.example` | The variables that overlay needed |

`docker-compose.dokploy.yml` does the same job and more — it is the actual production
stack, and it has been run locally end to end — so the overlay was two files describing
a third way to do something already covered twice.

To check a production build locally now:

```bash
docker compose -f docker-compose.dokploy.yml --env-file .env up -d --build
```

## A one-off report generator

| File | What it was |
|---|---|
| `build_flow_report.py` | Generated `docs/DocConnect_System_Flow_Current.pdf` |

Nothing references it, the PDF it produces is already committed, and it describes a
flow that several of this session's changes have since altered. Kept because it is the
only record of how that diagram was produced.

## Per-service environment files

| File | What it was |
|---|---|
| `backend/.env.example` | Backend-only variables for a non-Docker local run |
| `frontend/.env.example` | Just `API_URL` |
| `.env.dokploy.example` | Production variables, Dokploy-specific |

All three are replaced by one `.env.example` at the repo root. Three files meant the
same password could be written in two places and eventually disagree with itself; the
frontend one held a single variable that the compose files already set.

`backend/app/config.py` now looks for `../.env` as well as `./.env`, so running the
backend directly still picks up the root file.
