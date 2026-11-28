# Deploying the demo

| Piece | Where | Cost |
|---|---|---|
| Backend (FastAPI) + PostgreSQL | [Render](https://render.com), from `render.yaml` | Free |
| Frontend (Next.js) | [Vercel](https://vercel.com) | Free (Hobby) |

The browser only talks to the Vercel site. Vercel forwards `/api/*` to Render, so the login cookies stay first-party and no CORS setup is needed.

## 1. Backend on Render (about 10 minutes)

1. Sign in at https://dashboard.render.com with your GitHub account (`Mohammed-Sufiyan`) and allow access to the `docconnect` repo.
2. Click **New → Blueprint**, pick `Mohammed-Sufiyan/docconnect`, and keep the branch as `main`.
3. Render reads `render.yaml` and shows two resources: `nuvalyf-docconnect-db` (PostgreSQL) and `nuvalyf-docconnect-api` (web service).
4. Click **Apply**. The first build takes 3–5 minutes. On first start it creates the tables.
   **It loads no data** — the seeder is deliberately not part of the start command, because
   `app/seed.py` wipes the database (task P0-01). You get an empty, working API.
5. When the service shows **Live**, copy its URL (looks like `https://nuvalyf-docconnect-api.onrender.com`) and check:
   - `https://<your-api>.onrender.com/api/health` shows `{"ok":true}`
   - `https://<your-api>.onrender.com/docs` shows the API docs
6. **Create the first administrator.** Nothing can be managed until you do, and this is the
   only supported way (task P0-26). Render dashboard → the service → **Shell**:

   ```bash
   python -m app.create_admin --email you@example.com --name "Your Name"
   ```

   It prompts for a password (minimum 12 characters, three character classes, known
   defaults refused). For a non-interactive shell, set `DOCCONNECT_ADMIN_PASSWORD` first —
   never pass a password as a command-line argument. Then sign in at
   `https://<vercel-url>/admin/login`.

   Add clinic staff the same way: `--role clinic_admin --clinic-id <id>`.

## 2. Frontend on Vercel (about 5 minutes)

1. Sign in at https://vercel.com with the same GitHub account.
2. Click **Add New… → Project** and import `Mohammed-Sufiyan/docconnect`.
3. Set **Root Directory** to `frontend`. The framework is detected as Next.js; leave the build settings as they are.
4. Under **Environment Variables** add:
   - `API_URL` = your Render URL from step 1.6, with **no** trailing slash
5. Click **Deploy**. When it's done you get a URL like `https://docconnect-xyz.vercel.app`.

## 3. Check it works

Sign in at `https://<vercel-url>/admin/login` with the administrator you created in step 1.6.
That is the only account that exists on a fresh deploy; patients and doctors sign themselves
up, and doctors become visible once you verify them in the admin portal.

### Demo data (throwaway environments only)

The demo accounts (`patient@` / `doctor@` / `clinic@` / `admin@docconnect.dev`) and the live
queue come from the seeder, which **drops every table first**. Only ever run it against a
database you are willing to lose:

```bash
# Render dashboard -> the service -> Shell. DESTROYS ALL DATA.
DEMO_PASSWORD='something-only-you-know' python -m app.seed
```

Re-run it to move the demo's live queue to today. Then `/tv/1`, `/checkin/1`, `/poster/1`
and `/dr/kavya-rao` are worth a look.

Task P0-03 will make the seeder refuse to run when `ENVIRONMENT=production` at all. Until
then, treat it as a loaded gun.

## 4. On demo day

- **Wake the backend first.** Render's free tier sleeps after 15 minutes without traffic and takes about a minute to wake up. Open `https://<your-api>.onrender.com/api/health` 2 minutes before the demo, and keep a tab of the site open.
- **Fresh "today" data.** The demo data is built around the day it was loaded, so the doctor's live queue looks full only on that day. Re-run `python -m app.seed` from the Render shell to move it to today — see the warning above, it wipes everything first. (The old `DEMO_RESET_ON_START` flag is gone: it reloaded demo data on *every* restart, and on the free tier the service restarts whenever it wakes from sleep, so one forgotten `true` destroyed the database several times a day.)
- The demo doctor's queue runs **8 AM – 10 PM India time**. Outside those hours the live queue is empty.

## 5. Updating

Push to `main` on GitHub. Render and Vercel both redeploy on their own.

## Free-tier limits to know

- Render's free PostgreSQL expires after 30 days. For longer, upgrade it, or create a free [Neon](https://neon.tech) database and paste its connection string into the service's `DATABASE_URL` (the app accepts `postgres://…?sslmode=require` as is).
- Notifications go to the in-app inbox only; WhatsApp/SMS isn't connected.
- Before real patients: a paid plan in an Indian region, Alembic migrations instead of `auto_create_tables`, and the rest of `docs/PRODUCTION-READINESS-TASKS.md`. (Demo seeding is already out of the start command — task P0-01.)
