# Operational runbook

Tasks P1-25, P1-26, P1-28, P5-05. Written for whoever is on call, including the version
of you who has just been woken up.

Nothing here assumes you remember how the system is put together. Where a procedure is
dangerous, it says so and says why.

---

## 1. Shape of the system

```
Browser ──► Next.js (Vercel) ──/api/*──► FastAPI (Render web) ──┐
                                                                ├──► PostgreSQL
                                          Worker (Render worker)─┘
                                                                └──► Redis, S3
```

| Piece | What it does | What happens if it stops |
|---|---|---|
| **Vercel frontend** | Serves every page, proxies `/api/*` | Total outage |
| **FastAPI web** | All requests. Runs `alembic upgrade head` on boot | Total outage |
| **Worker** | Outbox delivery, visit reminders, session cleanup | Site works; EMR events queue up, reminders stop |
| **PostgreSQL** | Everything | Total outage |
| **Redis** | Rate-limit counters | Site works; limits fall back to per-instance counting |
| **S3** | Verification documents | Site works; document upload and review fail |

The worker is **not** on the request path. A worker outage is degraded, not down —
which matters at 3am when deciding whether to escalate.

---

## 2. First five minutes

```bash
curl https://<api>/api/health          # process alive
curl https://<api>/api/ready           # database and Redis reachable
```

`/api/ready` returns 503 with a `checks` object naming what failed. Then:

```bash
# Admin session required
curl -b cookies https://<api>/api/admin/metrics
```

| Field | Healthy | Act when |
|---|---|---|
| `outbox.lag_seconds` | < 120 | **> 900** — delivery has stopped, not just slowed |
| `outbox.dead` | 0 | **> 0** — events gave up; see §4 |
| `reminders.overdue` | 0 | **> 0** — the worker's reminder sweep is not running |
| `db_pool.checkedout` | < `size` | at `size` **and** `overflow` climbing — pool exhaustion |
| `today.in_consult` | ≤ 1 per practice | more than one means a stuck `in_consult` row |

Logs are JSON, one object per line, each with `request_id`. To trace a user's report,
ask them for the reference shown on the error page — that is the `request_id`, also
returned in the `X-Request-ID` header.

```bash
# everything about one request
grep '"request_id":"<id>"' app.log | jq .
# slowest requests in the last run
jq -r 'select(.extra.duration_ms > 1000) | "\(.extra.duration_ms)ms \(.extra.http_path)"' app.log
```

---

## 3. SLOs (P1-25)

Targets, not promises to patients. The point is to make "is this bad enough to wake
someone" a decision with an answer.

| Service level | Target | Measured by |
|---|---|---|
| Availability (patient-facing reads) | 99.5% monthly | uptime monitor on `/api/ready` |
| Booking success | 99% of valid attempts | `POST /api/patient/appointments` non-5xx |
| Read latency p95 | < 500 ms | `extra.duration_ms` on GET routes |
| Live queue freshness | < 15 s | poll interval; see P2-14 |
| EMR delivery | 99.9% within 15 min | `outbox.lag_seconds` |
| Reminder delivery | 99% sent before the visit | `reminders.overdue` |

**Error budget.** 99.5% monthly is ~3h 40m. Spend more than half in a month and the
next cycle takes reliability work over features.

### When to wake someone

| Severity | Means | Response |
|---|---|---|
| **Sev 1** | Nobody can book or sign in; data loss suspected; a breach | Immediately, any hour |
| **Sev 2** | A portal broken; `outbox.lag_seconds > 900`; a doctor cannot run their queue | Within 1h in clinic hours (8am–10pm IST) |
| **Sev 3** | Reminders stopped; one clinic affected; degraded performance | Next working morning |

Clinic hours are 8am–10pm IST. A Sev 2 at 2am can wait until 7am; the same fault at
9am cannot — the queue is live and patients are in waiting rooms.

**Not yet in place:** a paging rota and an alert pipeline. The metrics and SLOs exist;
`P1-20` (uptime monitoring) and the on-call schedule itself still need an account and a
team decision.

---

## 4. Procedures

### Outbox has stopped delivering

```bash
curl -b cookies 'https://<api>/api/admin/outbox?status=dead'
```

Events go `pending` → retried with backoff (1m, 5m, 30m, 2h, 6h) → `dead`. Dead almost
always means the receiver was down for hours, not that the event was bad.

Once the EMR is healthy:

```bash
curl -b cookies -X POST https://<api>/api/admin/outbox/replay \
  -H 'Content-Type: application/json' -d '{}'            # all dead events
curl -b cookies -X POST https://<api>/api/admin/outbox/replay \
  -H 'Content-Type: application/json' -d '{"event_ids":[123,124]}'   # just these
```

Safe to replay: each event carries an `Idempotency-Key` the receiver dedupes on.

### Reminders have stopped

`reminders.overdue > 0` means the sweep is not running. Check the worker is up and
look for `reminder worker started` in its logs. Only one worker does the sweep per
tick — it takes a PostgreSQL advisory lock — so if a worker died holding it, the lock
releases automatically when its connection drops. Restarting the worker is the fix.

### Connection pool exhausted

Symptoms: requests time out, `db_pool.checkedout` sits at `size`, logs show pool
timeouts. Usually one slow query holding connections. `db_statement_timeout_ms`
(15s) caps any single statement, so a true deadlock should clear itself. If not:

```sql
SELECT pid, now() - query_start AS running, left(query, 120)
FROM pg_stat_activity WHERE state <> 'idle' ORDER BY running DESC LIMIT 10;
SELECT pg_cancel_backend(<pid>);   -- cancel the query
SELECT pg_terminate_backend(<pid>);-- only if cancel does not work
```

### A doctor is stuck "in consult"

A crashed browser can leave an `in_consult` row, which blocks "call next" for that
practice. The doctor can complete the visit from their own queue screen. If they
cannot, a platform admin reopening the day clears the session state.

### Deleting audit history

`audit_log` and `prescription_versions` have triggers that refuse UPDATE and DELETE
(task P0-32). This is deliberate. Retention work must disable the trigger explicitly,
inside a transaction, so removing audit history is always a conscious act:

```sql
BEGIN;
ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only;
DELETE FROM audit_log WHERE at < now() - interval '7 years';
ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only;
COMMIT;
```

### Restore from backup

**Rehearse this before you need it** (task P1-29). An untested backup is not a backup.

1. Restore to a **new** database. Never over the live one.
2. `alembic current` — confirm the revision matches the running code.
3. Spot-check: recent appointments, a prescription with its frozen versions, audit rows.
4. Repoint `DATABASE_URL` and restart.

Documents live in S3, not the database. A restore gives you rows referencing objects —
check S3 versioning covers the same window, or the two will disagree.

### Rotating secrets (P1-28)

| Secret | Effect of rotating | Notes |
|---|---|---|
| `JWT_SECRET` | **Signs everyone out** | Also voids any open document link (15 min), outstanding sign-in codes (5 min) and unclicked email-verification links — all short-lived. MFA recovery codes are **not** affected: they are salted, not keyed to this (SEC-04). Rotate during a quiet hour and tell doctors first |
| `POSTGRES_PASSWORD` | **API down if done in the wrong order** | PostgreSQL keeps the password in its data volume, so editing the variable alone locks the backend out. Change it inside the database first — procedure below |
| `REDIS_PASSWORD` | Rate limits fall back to per-instance counters for a moment | Redis restarts with the new password on redeploy; its data is kept |
| `DOCCONNECT_ADMIN_PASSWORD` | Nothing | Only used to create the first admin on an empty database. Changing it does **not** change an existing account — use the admin panel |
| S3 credentials | Uploads/reads fail until updated | Overlap the keys: add new, deploy, remove old |
| `EMR_WEBHOOK_SECRET` | Receiver rejects events | Coordinate with the EMR team; events retry, so a short mismatch is recoverable |
| `HMS_*` | Video rooms fail to create | Falls back to test mode, which is worse than an error — verify afterwards |

After any rotation, confirm `/api/ready` and make one real booking.

#### Rotating everything after a leak (SEC-02)

Generate the new values **on your own machine**, and never paste them into a chat, a
ticket or an email — that is how they leak.

```bash
openssl rand -hex 32   # JWT_SECRET
openssl rand -hex 24   # POSTGRES_PASSWORD
openssl rand -hex 24   # REDIS_PASSWORD
```

1. **The database password first, inside PostgreSQL.** Dokploy → the `postgres` service →
   **Terminal**:
   ```bash
   psql -U docconnect -d docconnect
   ```
   then at the `docconnect=#` prompt type `\password docconnect` and paste the new value
   twice. `\password` neither echoes it nor keeps it in shell history.
2. **Straight away**, put all three new values in Dokploy's **Environment** tab (and in
   your local `.env`, if that is where you keep the master copy).
3. **Redeploy at once.** Between steps 1 and 3 the running backend still has the old
   password, so any new database connection it opens fails; keep that gap to a minute.
   The redeploy restarts Redis on its new password, gives the backend, worker and backup
   job the new database password, and signs everyone out.
4. Check: `/api/ready` returns `"database":"ok"` and `"redis":"ok"`, and you can sign in to
   `/admin`.

Doing step 2 before step 1 is the outage: the new backend cannot connect, and because
Dokploy has already stopped the old one, the API is down until the database is told.

A rotation is a deploy, because secrets come from the environment. There is no runtime
reload — deliberately: a secret that can change without a deploy changes without review.

---

## 5. Cost model (P1-26)

Most of this is per-use and scales with patients, so it is worth watching before it
surprises anyone. Figures are the order of magnitude to plan against, not quotes.

| Item | Driver | Notes |
|---|---|---|
| PostgreSQL (managed, India) | storage + connections | The floor cost. Free tiers expire — `P0-23` |
| Redis | tiny | Rate-limit counters only |
| S3 (ap-south-1) | documents × size | ~2–3 files per doctor at ≤10 MB. Small; egress is the variable part |
| Render web + worker | instances | Two services now, not one |
| **100ms video** | **per participant-minute** | Scales with consults. The item most likely to surprise |
| **WhatsApp** | **per conversation** | Utility-template pricing; reminders are high volume |
| **SMS (MSG91)** | **per message** | OTP on every login adds up |
| Razorpay | % per transaction | Netted against the commission |
| Sentry | events/month | Sampling is set to 0.1 for traces |

Setting any of these up: [integrations.md](../deploy/integrations.md).

**Watch first:** video minutes, WhatsApp conversations, SMS volume. All three are
per-patient and all three are off today, so the first month they are on is the one to
watch closely. Set budget alerts before enabling any of them (feature flags make that
a config change — `P1-27`).

---

## 6. Deploys

```bash
# Render redeploys on push to main. The web service migrates, then serves:
alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

- A failed migration fails the deploy, and the previous release keeps serving. That is
  the intended behaviour: better stale than running new code on an unmigrated schema.
- The **web** service migrates; the worker does not, so the two cannot race.
- The app refuses to boot with any dev-only setting in a protected environment
  (task P0-04). Read the error — it lists every problem, not just the first.

**Rollback:** redeploy the previous commit. If that release predates a migration, check
whether the migration is backward-compatible before rolling back the database —
`downgrade` exists for every revision, but the prescription-defaults repair is
deliberately irreversible, because undoing it would republish prescriptions to patients
that their doctor never released.

**First deploy of a fresh environment** needs an administrator, since the seeder cannot
run there:

```bash
python -m app.create_admin --email you@example.com --name "Your Name"
```
