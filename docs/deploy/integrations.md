# Integrations

Video consults, EMR sync, error tracking and Google sign-in. All four are **off by
default and safe to leave off** — the app runs without them, which is why only the video variables appear in
`.env.example` at all. The EMR and S3 variables are read if you set them and are
documented here rather than cluttering a file you have to fill in on day one.

Two of them fail *quietly* rather than loudly, which is the thing to understand before
you start. Video with no keys serves a working booking flow and a placeholder call
screen. The EMR webhook with no URL records every event as "skipped". Both look like
success from the outside. So the first thing to know is how to check:

```bash
curl -b cookies https://your-domain.com/api/admin/features
```

```json
{
  "integrations": {
    "video": { "provider": "test", "live": false,
               "missing": ["HMS_ACCESS_KEY", "HMS_SECRET", "HMS_TEMPLATE_ID", "HMS_SUBDOMAIN"] },
    "emr_sync": { "live": false, "signed": false },
    "error_tracking": { "live": false },
    "document_storage": "volume",
    "rate_limit_store": "redis"
  }
}
```

`"provider": "test"` means placeholder calls. `"100ms"` means real ones. The `missing`
list names the exact variables still empty.

---

## 1. Video consults

### Two switches, and both are needed

This is the only integration where a half-configured state is actively dangerous, so
start here:

```ini
ENABLED_FEATURES=waitlist,doctor_self_serve_onboarding,video_consults   # makes it bookable
HMS_ACCESS_KEY=...                                                      # makes the call real
```

The flag decides whether a patient can book a video slot. The keys decide whether the
call happens. Get them out of step and you have a consultation that cannot take place:
with no keys the call screen is a *placeholder*, not an error, so the booking confirms,
the reminder sends, and nothing looks wrong until the patient is sitting in front of a
dead link.

The app will not let that reach production — it refuses to start with `video_consults`
enabled and no provider configured. In development it is allowed on purpose, because
walking the flow in test mode is useful.

### Choosing a provider

**100ms is what the code implements today.** The app creates one room per appointment
and sends both sides to 100ms's own hosted call page, so there is no video UI to build
or maintain.

**[Cloudflare RealtimeKit](https://developers.cloudflare.com/realtime/realtimekit/)** is
worth revisiting, but not yet. It is the former Dyte product, which Cloudflare
[acquired and folded in](https://blog.cloudflare.com/introducing-cloudflare-realtime-and-realtimekit/),
and its published GA rate of **$0.002 per audio/video participant-minute** is roughly
half what 100ms charges — about ₹0.05 for a 15-minute two-person consult. Three reasons
to wait:

- **It is still in beta**, free for now, with
  [no GA date](https://developers.cloudflare.com/realtime/realtimekit/pricing) and rates
  described as subject to change. For something a doctor and patient depend on
  mid-consultation, that is a different class of risk from beta in an internal tool.
- **No documented India region or media residency control.** This app pins every 100ms
  room to `"region": "in"` deliberately. Cloudflare's SFU routes automatically across
  its network, and the
  [Data Localization Suite](https://www.cloudflare.com/data-localization) covers HTTP
  traffic and logs rather than real-time media. Moving would trade away a property we
  currently have and need.
- **It is an SDK, not a hosted page.** `RealtimeKitProvider` and `RtkMeeting` from
  [`@cloudflare/realtimekit-react-ui`](https://developers.cloudflare.com/realtime/realtimekit/ui-kit/),
  a per-participant `authToken` minted by the backend, and a call screen you own —
  camera and microphone permissions, mobile layout, reconnection. That is a frontend
  build, not a configuration change.

`app/services/video.py` keeps the provider behind one interface (`provider()`,
`ensure_room()`, `join_url()`, `close_room()`), so adding RealtimeKit later is a new
backend in that module plus the call screen — not a rewrite of the booking flow.

### The 100ms variables

Four values, and **one detail that is easy to get wrong**: the role names in your
template have to match what the app asks for.

```ini
HMS_ACCESS_KEY=
HMS_SECRET=
HMS_TEMPLATE_ID=
HMS_SUBDOMAIN=
# Only if your template's roles are not called host/guest:
HMS_ROLE_DOCTOR=host
HMS_ROLE_PATIENT=guest
```

### Step 1 — create the account and workspace

1. Sign up at [dashboard.100ms.live](https://dashboard.100ms.live).
2. Create a workspace. **Choose India (`in`) as the region** if asked — the app creates
   every room with `"region": "in"` so consultations stay on Indian infrastructure,
   which also matters for the data-localisation requirement.

### Step 2 — create a template with two roles

This is the step that decides whether it works.

1. **Templates → Create Template**, and start from the **Video Conferencing** preset.
2. Open **Roles**. You need exactly two, named to match the variables above:

   | Role name | Who | Permissions |
   |---|---|---|
   | `host` | the doctor | publish audio + video + screen, can end the room, can mute others |
   | `guest` | the patient | publish audio + video, no moderation rights |

   The preset usually ships with `host` and `guest` already, in which case leave the
   names alone and keep the defaults in `.env`. If your template calls them something
   else — `broadcaster` / `viewer`, say — either rename them or set
   `HMS_ROLE_DOCTOR` / `HMS_ROLE_PATIENT` to the names you have. A mismatch does not
   fail at startup; it fails when someone tries to join, with
   *"The video room isn't set up for this role"*.

3. **Turn recording OFF.** These are medical consultations. Recording one requires
   consent you have not collected and retention rules the app does not implement yet,
   so the template must not do it silently. Check both **Recording** and
   **Auto-start recording** are disabled.

4. **Enable the Prebuilt UI** for the template. The app sends people to
   `https://<subdomain>.app.100ms.live/meeting/<code>`, which is 100ms's own hosted call
   page — so there is no video UI to build, but the Prebuilt has to be switched on.

### Step 3 — collect the four values

| Variable | Where |
|---|---|
| `HMS_ACCESS_KEY` | **Developer** section → App Access Key |
| `HMS_SECRET` | **Developer** section → App Secret. Shown once; copy it then |
| `HMS_TEMPLATE_ID` | **Templates** → your template → the id in the URL or the Template ID field. Looks like `65f1c2...` |
| `HMS_SUBDOMAIN` | Just the first label of your room URL: `nuvalyf` for `nuvalyf.app.100ms.live`, **not** the whole URL |

`HMS_SECRET` signs the management tokens the app uses to create rooms. Treat it like
`JWT_SECRET` — it is not a public key.

### Step 4 — deploy and verify

Put the values in `.env` locally and in Dokploy's Environment tab, then redeploy.

```bash
curl -b cookies https://your-domain.com/api/admin/features | jq .integrations.video
# expect: "provider": "100ms", "live": true, "missing": []
```

Then do it for real, because the four variables being present is not proof that the
template is right:

1. Book a **video** appointment as a patient.
2. Open the visit and accept the telemedicine consent — the join button stays disabled
   until you do, and the room opens 10 minutes before the slot.
3. Sign in as the doctor, open the same appointment, and join.
4. Both sides should land on the 100ms call page and see each other.

If the doctor joins and the patient cannot (or vice versa), it is almost always the role
names — the app asked for a role your template does not have.

### How it behaves

- **One room per appointment**, created on first join and reused afterwards, so a
  dropped call can be rejoined on the same link.
- **The room is disabled when the visit is completed**, so the link stops working
  rather than staying open indefinitely.
- **Join window:** from 10 minutes before the slot until 60 minutes after it ends.
- **If the doctor never joins**, the patient may cancel without penalty after 20
  minutes and the cancellation is recorded as the doctor's no-show.
- **If 100ms is unreachable**, joining returns a 503 with a readable message rather
  than a stack trace. Bookings are unaffected.

### Cost

100ms bills **per participant-minute**. A consult is two participants, so a 15-minute
visit is ~30 participant-minutes. This is the integration most likely to surprise you
on a bill as volume grows — set a budget alert in the 100ms dashboard before you turn
it on. There is more on this in [the runbook](../ops/runbook.md#5-cost-model-p1-26).

---

## 2. EMR sync — outbound webhook

```ini
EMR_WEBHOOK_URL=https://emr.yourdomain.com/hooks/docconnect
EMR_WEBHOOK_SECRET=
```

Unlike 100ms this is **your own endpoint**, not a third-party service. The app POSTs
patient and visit events to it; you build the receiver. Both variables are read if
present but are not in `.env.example`, because there is nothing to fill in until that
endpoint exists — and until then every event is recorded as `skipped` rather than lost.

Generate the secret the same way as the others, and share it with whoever runs the EMR:

```bash
openssl rand -hex 32
```

**Setting the URL without the secret refuses to boot** — patient events would otherwise
be sent unsigned and your receiver could not tell they came from DocConnect.

### What you receive

```http
POST /hooks/docconnect
Content-Type: application/json
X-DocConnect-Event: appointment.booked
Idempotency-Key: 9f2c1e7a4b6d48f0a1c3e5d7b9f2a4c6
X-DocConnect-Signature: sha256=3b1f...
```

```json
{
  "event": "appointment.booked",
  "id": "9f2c1e7a4b6d48f0a1c3e5d7b9f2a4c6",
  "aggregate_id": "4821",
  "occurred_at": "2026-11-27T11:05:00",
  "data": { "appointment_id": 4821, "code": "DC-K7M2QX", "doctor_id": 3,
            "patient_profile_id": 118, "start_at": "2026-11-27T17:30:00",
            "mode": "in_clinic" }
}
```

Events sent: `patient.created`, `appointment.booked`, `appointment.cancelled`,
`appointment.completed`, `appointment.no_show`, `prescription.shared`.

### Verifying the signature

The signature is HMAC-SHA256 over the **raw request body** with your secret. Verify
against the bytes as received — re-serialising the parsed JSON changes the whitespace
and the signature will not match.

```python
import hashlib, hmac

def verify(raw_body: bytes, header: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    # compare_digest: constant time, so a wrong signature leaks nothing by timing
    return hmac.compare_digest(header.removeprefix("sha256="), expected)
```

```javascript
import crypto from "node:crypto";

function verify(rawBody, header, secret) {
  const expected = crypto.createHmac("sha256", secret).update(rawBody).digest("hex");
  const given = header.replace(/^sha256=/, "");
  return given.length === expected.length &&
    crypto.timingSafeEqual(Buffer.from(given), Buffer.from(expected));
}
```

### What your receiver must do

**Return 2xx, and dedupe on `Idempotency-Key`.** Both matter:

- Anything ≥ 300 is treated as a failure and retried with backoff — 1m, 5m, 30m, 2h,
  6h — then marked `dead`. Nothing is lost: dead events can be replayed from the admin
  API once you are healthy again (see [the runbook](../ops/runbook.md)).
- Because of those retries, and because more than one worker may claim an event, the
  **same event can arrive twice**. The `Idempotency-Key` is stable across every retry of
  one event, so storing it and ignoring repeats is what keeps a visit from being
  recorded twice in a patient's record.

### Consent

Events carrying patient data are only sent when that patient has granted `emr_sync`
consent. Without it the event is recorded as `skipped` — delivered to nobody,
deliberately, and visible in the admin outbox view. This is a DPDP requirement, not a
preference, so there is no switch to bypass it.

---

## 3. Error tracking — Sentry

```ini
SENTRY_DSN=
```

1. Create a project at [sentry.io](https://sentry.io) and choose **Python → FastAPI**.
2. Copy the DSN it shows — `https://<key>@o<org>.ingest.sentry.io/<project>`.
3. Paste it into `SENTRY_DSN`. That is all that is required.

`RELEASE` is read if you set it, and tags every error with the version that produced it.
It is not in `.env.example` and nothing fills it in automatically: the deploy is a
webhook telling Dokploy to pull and rebuild, so GitHub Actions never touches the running
service's environment. If you want release tagging, set it by hand in Dokploy's
Environment tab when you deploy. Sentry is useful without it.

Both the API and the worker report, so a failed EMR delivery is as visible as a failed
request.

**What is stripped before anything leaves the process:** request bodies, cookies, and
local variables (which on this codebase means patient rows). Header values are scrubbed
against the same sensitive-key list the logger uses. Trace sampling is 10%.

It is worth having. Without it, the only record of a 500 is a log line nobody is
watching.

---

## 4. Google sign-in (patients)

```ini
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=   # optional
```

Adds **Continue with Google** to the patient sign-in and sign-up pages. Until both the ID
and the secret are set the button is hidden and the endpoints answer 404.

1. [Google Cloud Console](https://console.cloud.google.com/) → create (or pick) a project.
2. **APIs & Services → OAuth consent screen**: user type *External*; app name
   "NuvaLyf DocConnect"; support email; your domain under *Authorised domains*; the
   privacy and terms links (`https://your-domain/legal/privacy`, `/legal/terms`).
   Scopes: `openid`, `email`, `profile` only — no sensitive scopes, so no Google review
   is needed. **Publish** the app, or only listed test users can sign in.
3. **APIs & Services → Credentials → Create credentials → OAuth client ID**, type
   *Web application*. Under **Authorised redirect URIs** add exactly:
   `https://your-domain/api/auth/patient/google/callback`
4. Copy the client ID and secret into Dokploy's Environment tab and redeploy.
5. Check: `curl https://your-domain/api/auth/patient/google` answers `{"enabled": true}`,
   and the button appears on `/login`.

`GOOGLE_REDIRECT_URI` is only needed if the site is served on a different address from
the first `CORS_ORIGINS` entry; it must match the console setting character for
character, or Google refuses with `redirect_uri_mismatch`.

**How it behaves.** Patients only. Google has already proved the email address, so there
is no emailed code. An existing patient with the same address is signed in to that
account. An address belonging to a doctor or administrator is refused and sent to its
own sign-in, and an account with an authenticator app is sent to the password sign-in,
so a second factor is never skipped. An account created through Google has no usable
password and signs in with Google. Nothing Google returns is stored except the name and
email address.

---

## What is not implemented yet

These appear in `ENABLED_FEATURES` but have no implementation behind them. **Do not add
them** — listing one exposes endpoints that cannot work:

| Feature | Needs |
|---|---|
| `payments` | Razorpay integration + KYC |
| `no_show_deposits` | payments first |
| `whatsapp` | Meta WhatsApp Cloud API + template approval |
| `sms` | MSG91 + DLT-registered templates (weeks of telco lead time). Mobile sign-in is off until then |
| `email` | Booking confirmations and reminders by email. (Sign-up codes by email already work, without this flag: see the Email section of `.env.example`) |

Tracked as P3-01 … P3-07 in
`docs/ops/production-readiness.md`. Notifications currently go to
the in-app inbox only, which works — `notify()` is already the single fan-out point, so
adding a channel is a handler there rather than a rewrite.
