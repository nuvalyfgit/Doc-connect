# Deploying DocConnect on Dokploy

Everything the stack needs — API, worker, PostgreSQL, Redis and the frontend — is in
`docker-compose.dokploy.yml`. You point Dokploy at this repository, paste in the
environment, add your domain, and press Deploy.

The whole stack has been run locally exactly as Dokploy runs it (external
`dokploy-network`, production image targets, `ENVIRONMENT=production`) and verified end
to end, so the compose file is known-good rather than hopeful.

**Honest note on "one click":** Dokploy's one-click gallery is for templates contributed
to Dokploy's own repository. For your own application the shortest real path is the five
steps below — about ten minutes, most of it waiting for the first build.

---

## What you are deploying

```
Internet ──► Traefik (Dokploy) ──► frontend ──/api/*──► backend ──► postgres
                                   (the only                 │        redis
                                    public service)        worker ────┘
```

Only `frontend` gets a domain. The browser talks to it and nothing else: Next.js
proxies `/api/*` to the backend over the private network. That is what keeps the auth
cookies first-party and leaves the API with no public surface at all — so there is
nothing to harden on a second domain, because there isn't one.

`worker` runs the outbox delivery and visit reminders. It is deliberately a separate
service: while those loops ran inside the API, the app could not be scaled past one
instance without double-delivering every EMR event and sending every reminder twice.

---

## Step 1 — filling in .env

There is **one** environment file, `.env` at the repo root, and every service reads
from it — frontend, backend, worker, PostgreSQL and Redis. There is no per-service env
file: a password in two places is a password that will eventually disagree with itself.

```bash
cp .env.example .env
```

Then work through it top to bottom. Only the first two sections need thought; the rest
have working defaults.

### Step 1 — your domain (2 values)

```ini
PUBLIC_URL=https://docconnect.yourdomain.com
ALLOWED_HOSTS=docconnect.yourdomain.com
```

- `PUBLIC_URL` must be the **https** URL with **no trailing slash**, and must match the
  domain you add in Dokploy's Domains tab exactly. It drives CORS, canonical URLs, Open
  Graph tags and the sitemap, so a mismatch shows up as a broken API *and* wrong SEO.
- `ALLOWED_HOSTS` is the same host without the scheme. Add `www.` as a second
  comma-separated entry if you serve that too. The internal container names are always
  allowed alongside it, so this cannot break the health checks or the API proxy.

### Step 2 — the three secrets (generate, don't invent)

Run each command and paste the output. Use a different value for each.

```bash
openssl rand -hex 32    # -> JWT_SECRET
openssl rand -hex 24    # -> POSTGRES_PASSWORD
openssl rand -hex 24    # -> REDIS_PASSWORD
```

No OpenSSL to hand? Any of these works:

```bash
python -c "import secrets; print(secrets.token_hex(32))"      # JWT_SECRET
head -c 32 /dev/urandom | xxd -p -c 32                        # macOS / Linux
```

On Windows PowerShell:

```powershell
-join ((1..32) | ForEach-Object { '{0:x2}' -f (Get-Random -Max 256) })
```

```ini
JWT_SECRET=<64 hex characters>
POSTGRES_PASSWORD=<48 hex characters>
REDIS_PASSWORD=<48 hex characters>
```

Three things worth knowing before you move on:

- **`JWT_SECRET` signs every session.** Rotating it later signs all users out at once —
  see [the runbook](../ops/runbook.md#rotating-secrets-p1-28). Pick it once.
- **`POSTGRES_PASSWORD` is baked into the database volume when it is first created.**
  Set it *before* the first deploy. Changing this line afterwards does not change the
  password inside PostgreSQL, so the backend would simply stop being able to connect.
- **Do not use a password containing `$`.** Compose treats `$` as the start of a
  variable, so it would be mangled. Hex output from the commands above never contains
  one.

### Step 3 — database and cache names (leave as they are)

```ini
POSTGRES_USER=docconnect
POSTGRES_DB=docconnect
```

Only change these before the first deploy, for the same volume reason as the password.

### Step 4 — document storage (leave as it is)

```ini
UPLOADS_PERSISTENT=true
```

`UPLOADS_PERSISTENT=true` tells the app that `UPLOAD_DIR` is on a volume that survives
a redeploy, which is true on Dokploy — the compose file mounts a named volume for it.
That is enough to boot and enough to work. **Back that volume up**, because one volume
is also one point of loss.

The app refuses to boot if it has nowhere durable at all, which is deliberate: these are
doctors' government IDs and registration certificates. Object storage is supported as
the better long-term answer — set `S3_BUCKET`, `S3_REGION`, `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY` and the volume is ignored — but it is not needed to launch, so
those lines are not in `.env.example`.

### Step 5 — platform behaviour (defaults are fine)

```ini
TIMEZONE=Asia/Kolkata
MARKETPLACE_COMMISSION_PCT=10
REMINDERS_ENABLED=true
ENABLED_FEATURES=waitlist,doctor_self_serve_onboarding
```

`MARKETPLACE_COMMISSION_PCT` here is only the **starting** value. The live rate is a
platform setting you change in the admin panel under **Settings**, with no deploy and
with every change written to the audit log — see
[the admin panel section](#changing-the-commission-and-payment-settings) below. Once it
has been changed there, editing this line does nothing.

`video_consults` is deliberately **not** in the list. Video needs a provider, and
without one the call screen is a placeholder — a patient could book a consultation that
cannot happen. The app refuses to start in production with the feature on and no
provider configured. Add it once video is set up:
[integrations.md](integrations.md#1-video-consults).

Do **not** add `payments`, `whatsapp`, `sms` or `email`: they are not implemented yet,
and listing one would expose endpoints that cannot work.

### Step 6 — error tracking (optional, recommended)

```ini
SENTRY_DSN=
```

Leave it empty to run without it. To enable: create a project at sentry.io, choose
**Python / FastAPI**, and paste the DSN it shows. Patient data is stripped before
anything leaves the process — request bodies, cookies and local variables are all
dropped.

If you want errors tagged with the version that produced them, set `RELEASE` to
something that changes per deploy. It is not in `.env.example` because nothing can fill
it in for you: the deploy is a webhook that tells Dokploy to pull and rebuild, so GitHub
Actions never touches the running service's environment. Sentry works fine without it.

### Step 7 — video consults (optional, later)

```ini
HMS_ACCESS_KEY=
HMS_SECRET=
HMS_TEMPLATE_ID=
HMS_SUBDOMAIN=
```

Leave every line empty for now, and leave `video_consults` out of `ENABLED_FEATURES`
while they are. That pair is the only configuration in this file where an inconsistency
is dangerous rather than merely wrong:

- **With the keys empty, video falls back to a test mode** — a placeholder call screen,
  not an error. So the feature switched on with no keys means patients can book video
  appointments that cannot take place, and nothing looks broken until one of them is
  waiting at a dead link. The app refuses to start in that state rather than serve it.
- **Setting the keys alone changes nothing.** The feature flag is what makes video
  bookable; the keys only decide whether the call is real.

Choosing a provider, the full 100ms walkthrough, and why Cloudflare RealtimeKit is worth
revisiting later: [integrations.md](integrations.md#1-video-consults).

EMR sync is set up the same way and is documented there too. It is not in `.env.example`
because it POSTs patient events to an endpoint **you** run, so there is nothing to fill
in until that endpoint exists.

### Check it before deploying

```bash
# Every required value present, and no leftover placeholder?
grep -E '^(PUBLIC_URL|JWT_SECRET|POSTGRES_PASSWORD|REDIS_PASSWORD)=' .env

# Does Compose resolve it without complaint?
docker compose -f docker-compose.dokploy.yml config >/dev/null && echo OK
```

The second command fails loudly and names the variable if any required one is missing.

Finally, **paste the filled-in contents into Dokploy's Environment tab.** Dokploy does
not read your local `.env` — it substitutes from what you give it there. Your local
`.env` is for running the stack on your own machine, and it is gitignored.

## Step 2 — create the service in Dokploy

1. **Project → Create Service → Compose**
2. **Provider:** GitHub (or Git), and select this repository, branch `main`
3. **Compose Path:** `docker-compose.dokploy.yml`
4. **Compose Type:** Docker Compose (not Stack — Stack has no `build:` support, and
   this file builds the images from source)

> **Leave "Auto Deploy" OFF.** With it on, Dokploy rebuilds the moment you push and the
> test gate in `.github/workflows/deploy.yml` never gets a say. The whole point of the
> pipeline is that a push only reaches production once the tests pass.

5. **Environment** tab → paste the whole contents of the `.env` you filled in at
   step 1. Dokploy does not read your local file; it substitutes from what you give it
   here.

The application **refuses to boot** if any dev-only setting is still in place — a
public signing key, the OTP echo, insecure cookies. If a deploy fails at startup, read
the log: it lists every problem at once, with the fix for each.

## Step 3 — add your domain

**Domains** tab → **Add Domain**:

| Field | Value |
|---|---|
| Service | `frontend` |
| Host | `your-domain.com` |
| Port | `3000` |
| HTTPS | on, with Let's Encrypt |

Dokploy injects the Traefik labels itself, which is why there are none in the compose
file — hand-written ones would fight with the generated set. Point your DNS A record at
the server first, then give Traefik a few seconds for the certificate.

Do **not** add a domain for `backend`. It is reached only through the frontend proxy.

## Step 4 — deploy, then create your administrator

Press **Deploy**. The first build takes several minutes; after that layers are cached.

The backend runs `alembic upgrade head` before serving, so new code never runs against a
schema that did not migrate. Be clear about what a failure costs, though: Dokploy deploys
a compose stack with `docker compose up -d`, which **stops the old backend before
starting the new one**. A failed migration therefore leaves the API down — the container
restarts and retries — until you fix it or redeploy the previous commit. Each migration
runs in a transaction, so a failed one leaves the schema on the previous revision and the
redeploy works. (A failed *build* is gentler: the old containers keep running while
images build, so that does leave the previous release serving.)

Then, once it is healthy — **Terminal** tab on the `backend` service:

```bash
python -m app.create_admin
```

No arguments: it reads `DOCCONNECT_ADMIN_EMAIL`, `DOCCONNECT_ADMIN_NAME` and
`DOCCONNECT_ADMIN_PASSWORD` from the `.env` you filled in at Step 6. If you would rather
not put the password in the file, leave it blank and pass everything at the prompt
instead:

```bash
python -m app.create_admin --email you@example.com --name "Your Name"
```

Either way the password is never a command-line argument — argv shows up in shell
history, in `ps` output and in `docker inspect`.

This is the only way to create an administrator. The demo seeder calls `drop_all()` and
refuses to run outside a throwaway environment, so there is no account until you make
one. Sign in at `https://your-domain.com/admin/login`.

### Then delete the bootstrap lines from `.env`

Remove `DOCCONNECT_ADMIN_PASSWORD`, `DOCCONNECT_ADMIN_EMAIL` and
`DOCCONNECT_ADMIN_NAME` from Dokploy's Environment tab and redeploy.

Once the account exists the database holds only a hash of that password, so the
plaintext is no longer configuration — it is a second copy of the credentials to the
most privileged account on your platform, sitting in a UI that several people may be
able to open.

**The app reminds you, loudly, on every start.** While the password is still set *and*
an administrator exists, a protected environment logs an error naming the variables to
delete — in Dokploy's logs, and in Sentry if `SENTRY_DSN` is set. It deliberately does
not refuse to start. An earlier version did, and that made forgetting a time bomb:
Dokploy stops the old container before starting the new one, and a reboot restarts the
only container there is, so the next restart of any kind took the API down.

To add another administrator later, set the variables again for that one deploy, or pass
them inline for a single command:

```bash
DOCCONNECT_ADMIN_PASSWORD='...' python -m app.create_admin --email second@example.com --name "Second Admin"
```

A clinic administrator — one clinic, no access to platform settings — needs its clinic:

```bash
python -m app.create_admin --email desk@clinic.example --name "Front Desk"     --role clinic_admin --clinic-id 3
```

Verify:

```bash
curl https://your-domain.com/api/ready
# {"ok":true,"checks":{"database":"ok","redis":"ok"}}
```

---

## Changing the commission and payment settings

Sign in at `https://your-domain.com/admin/login` as a platform admin and open
**Settings**. Four values live there rather than in `.env`:

| Setting | Effect |
|---|---|
| **Marketplace commission** | The platform's cut of a consultation fee, 0–100%. Applies only to bookings that came through search — a doctor's own link, walk-ins and QR check-ins are always 0%. |
| **Free cancellation window** | How long before a visit a patient may cancel and be refunded in full. |
| **No-show deposit** | Refundable deposit taken at booking, as a percentage of the fee. |
| **Payout hold** | How long a fee is held before it settles to the doctor. |

The last three are shown greyed out and labelled *Not in use yet*: payments are not
built, so nothing reads them. They are visible on purpose — a control that looks live
and silently does nothing is worse than no control.

Three things worth knowing about the commission:

- **Changing it affects new bookings only.** The amount is computed once and stored on
  the appointment, so a change never rewrites what an existing booking owed.
- **Every change is audited** — old value, new value, who, when — under **Audit**. That
  is what makes the rate defensible when a doctor queries an invoice months later: the
  rate that applied to any appointment is whichever was in force at the time it was
  made.
- **`MARKETPLACE_COMMISSION_PCT` in `.env` is only the starting value.** Once the rate
  has been changed here, the stored value wins and the environment variable is ignored.
  A fresh deployment that has never touched this screen uses the variable, which is why
  adding this screen changed nothing for existing deployments.

A **clinic** admin cannot see or change any of it — these are platform-wide, and the API
refuses them with a 403 rather than hiding the screen and hoping.

---

## Continuous deployment

`.github/workflows/deploy.yml` already does this. Push to `main` and:

```
push ──► gate ──► deploy ──► verify ──► full suite
         ~2 min    Dokploy    polls      reported
                             /api/ready   after
```

The gate runs lint, types, the migration check, the frontend build, and the **critical**
test subset — around 45 tests in under two minutes, not the whole suite. The full suite
is the pull-request gate (`ci.yml`), so a commit reaching `main` has already passed
everything; re-running six minutes of tests before every deploy buys little and makes
shipping a fix slow, which is its own risk. The full suite still runs after the deploy,
so anything that reached `main` another way is reported rather than ignored.

`verify` then polls the live `/api/ready` for up to ten minutes and smoke-tests the
public paths, so a deploy that builds but does not serve fails the pipeline instead of
looking green.

### Connecting it

Two ways. **The webhook is simpler and is what I would use** — Dokploy's deploy API path
differs between versions, and the webhook URL is handed to you.

**Option A — webhook (recommended)**

1. In the Dokploy service, toggle **Auto Deploy** on *just long enough* to read the
   **Webhook URL** from the deployment logs, then **toggle it back off**. (On means
   Dokploy deploys on push, before the tests.)
2. GitHub → **Settings → Secrets and variables → Actions → Secrets**:
   - `DOKPLOY_WEBHOOK_URL` = that URL
3. Do **not** add the URL to GitHub's own repository webhooks. The workflow calls it,
   after the gate.

**Option B — API token**

1. Dokploy → your profile → **API/Tokens** → generate one.
2. GitHub **Secrets**: `DOKPLOY_URL` (e.g. `https://dokploy.your-server.com`),
   `DOKPLOY_API_KEY`, `DOKPLOY_COMPOSE_ID` (the id in the service's URL).
3. GitHub **Variables**: `DOKPLOY_DEPLOY_PATH` if your version differs from the default
   `/api/compose.deploy`. Check your instance's `/swagger` — the docs show
   `/api/application.deploy` for Applications and do not document the Compose path, so
   confirm it rather than trusting the default.

**Also set this GitHub Variable** (Variables tab, not Secrets — it is not a secret):

- `PUBLIC_URL` = `https://your-domain.com`, so `verify` knows what to poll and the
  frontend build bakes the right canonical URLs.

---

## Verification documents

Doctors upload government IDs and registration certificates. They need somewhere
durable, or a redeploy destroys them while the database keeps rows pointing at the files.

The compose file mounts a named volume and sets `UPLOADS_PERSISTENT=true`, which is an
honest claim on Dokploy — a named volume survives redeploys. **Back that volume up.**

S3 is still better, because one volume is also one point of loss. Set `S3_BUCKET`,
`S3_REGION` (`ap-south-1` — health data stays in India) and the AWS credentials, and the
volume is ignored. The app refuses to boot with neither configured.

## Backups

Dokploy can schedule PostgreSQL backups to S3. Set that up on day one, and then
**actually restore one** — see [the runbook](../ops/runbook.md#restore-from-backup). An untested
backup is not a backup. Note that documents live in the volume or S3, not the database,
so a restore gives you rows referencing objects; the two have to cover the same window.

## Things worth knowing

- **Postgres is inside the compose file.** Simple and self-contained, and the volume
  persists. If you would rather use a Dokploy-managed database, create it separately and
  point `DATABASE_URL` at it — then drop the `postgres` service and its `depends_on`
  entries.
- **PostGIS and pg_trgm** are created on first init by `docker/postgres/init/`. The
  search migration also creates `pg_trgm` itself if missing, so a managed database
  without the init script still works.
- **One backend worker process** (`--workers 1`), because a second would duplicate
  nothing now that background work is in its own service — but raise it only after
  checking `docs/ops/production-readiness.md`, since the comment there explains what
  is safe.
- **Features are off unless listed** in `ENABLED_FEATURES`. Payments, WhatsApp, SMS and
  email are not implemented yet; video falls back to a built-in test mode when the 100ms
  keys are absent, which is quieter than an error — so check it if you intend real video.
- **This is not yet ready for real patient data.** `docs/ops/production-readiness.md`
  tracks what remains; the compliance phase (DPDP erasure, the Telemedicine prescription
  format, a Grievance Officer page, medico-legal liability) needs a lawyer, not an
  engineer.

## If a deploy fails

| Symptom | Cause |
|---|---|
| Container exits immediately, log lists settings | A startup check failed. It names every problem and the fix — read it, do not retry |
| Backend restarting on an `alembic` error; `/api/*` fails | A migration failed and the API is **down** (the old container was already stopped). Fix the migration, or redeploy the previous commit — the failed migration rolled back, so the schema is still on the old revision |
| 502 from Traefik | Domain points at the wrong service or port. It is `frontend` on `3000` |
| Pages load, `/api/*` returns 500 | The frontend cannot reach the backend. Check both are on `dokploy-network` |
| `/api/ready` → `"redis":"not configured"` | `REDIS_URL` is unset or the password does not match. Rate limits fall back to per-instance counters; the site still works |
| Documents vanish after a redeploy | The uploads volume was recreated, or `UPLOAD_DIR` does not point at it |

Logs are JSON, one object per line, each with a `request_id` that is also returned in
the `X-Request-ID` header — so a user's report maps to exact log lines. More in
[the runbook](../ops/runbook.md).
