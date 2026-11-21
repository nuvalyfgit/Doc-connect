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
4. It asks for **DEMO_PASSWORD**. Type a password only you know; every demo account (patient, doctor, clinic, admin) will use it. Don't reuse a real password.
5. Click **Apply**. The first build takes 3–5 minutes. On first start it creates the tables and loads the demo data.
6. When the service shows **Live**, copy its URL (looks like `https://nuvalyf-docconnect-api.onrender.com`) and check:
   - `https://<your-api>.onrender.com/api/health` shows `{"ok":true}`
   - `https://<your-api>.onrender.com/docs` shows the API docs

## 2. Frontend on Vercel (about 5 minutes)

1. Sign in at https://vercel.com with the same GitHub account.
2. Click **Add New… → Project** and import `Mohammed-Sufiyan/docconnect`.
3. Set **Root Directory** to `frontend`. The framework is detected as Next.js; leave the build settings as they are.
4. Under **Environment Variables** add:
   - `API_URL` = your Render URL from step 1.6, with **no** trailing slash
5. Click **Deploy**. When it's done you get a URL like `https://docconnect-xyz.vercel.app`.

## 3. Check the live demo

| Portal | URL | Account |
|---|---|---|
| Patient | `https://<vercel-url>/login` | `patient@docconnect.dev` |
| Doctor | `https://<vercel-url>/doctor/login` | `doctor@docconnect.dev` |
| Clinic admin | `https://<vercel-url>/admin/login` | `clinic@docconnect.dev` |
| Platform admin | `https://<vercel-url>/admin/login` | `admin@docconnect.dev` |

All accounts use the `DEMO_PASSWORD` you set on Render. Also try `/tv/1`, `/checkin/1`, `/poster/1` and `/dr/kavya-rao`.

## 4. On demo day

- **Wake the backend first.** Render's free tier sleeps after 15 minutes without traffic and takes about a minute to wake up. Open `https://<your-api>.onrender.com/api/health` 2 minutes before the demo, and keep a tab of the site open.
- **Fresh "today" data.** The demo data is built around the day it was loaded, so the doctor's live queue looks full only on that day. To refresh it: Render → `nuvalyf-docconnect-api` → **Environment** → set `DEMO_RESET_ON_START` to `true` → **Save**. The service restarts with new demo data. Set it back to `false` after the demo, otherwise every wake-up wipes what you created.
- The demo doctor's queue runs **8 AM – 10 PM India time**. Outside those hours the live queue is empty.

## 5. Updating

Push to `main` on GitHub. Render and Vercel both redeploy on their own.

## Free-tier limits to know

- Render's free PostgreSQL expires after 30 days. For longer, upgrade it, or create a free [Neon](https://neon.tech) database and paste its connection string into the service's `DATABASE_URL` (the app accepts `postgres://…?sslmode=require` as is).
- Notifications go to the in-app inbox only; WhatsApp/SMS isn't connected.
- Before real patients: a paid plan in an Indian region, Alembic migrations instead of `auto_create_tables`, and removing the demo seeding from the start command.
