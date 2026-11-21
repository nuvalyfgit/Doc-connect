# 04 — Our Platform Design (DocConnect)

Goal: Practo-level core (discovery + booking + online consult) **plus** the gaps from doc 03: live queue, hybrid online↔offline care, transparent ranking, doctor-friendly pricing.

## 1. Three consultation modes, one engine

| Mode | Patient experience | Doctor side |
|---|---|---|
| **In-clinic (offline)** | Book slot or token → live queue ETA → check-in → visit | Queue screen, walk-in add, Rx |
| **Online — scheduled** | Book a video/audio slot with a chosen doctor | Same calendar, slot tagged `video` |
| **Online — instant** | Pick specialty → matched in < 5 min | Go online/offline toggle, accept requests |
| *(Phase 2)* Home visit | Book doctor/nurse at home | Route + time window |

A doctor sets **per-session mode**: e.g. Mon 10–1 in-clinic at Clinic A, Mon 8–9 PM online. The slot engine is the same; only `mode` and `location` differ.

## 2. Architecture (start as a modular monolith, split later)

Don't start with 15 microservices. One backend with clear modules, one Postgres, Redis, a queue. Split out **Consult/RTC** and **Search** first when load demands.

```mermaid
flowchart TB
  subgraph Apps
    PAT[Patient app - React Native / Flutter]
    WEB[Patient web - Next.js, SEO pages]
    DOC[Doctor + Reception app]
    ADM[Admin console]
  end
  GW[API Gateway / Nginx + Auth]
  PAT & WEB & DOC & ADM --> GW

  subgraph Backend[Backend - modular monolith]
    M1[auth & users]
    M2[providers & verification]
    M3[schedule & slots]
    M4[appointments]
    M5[queue - live ETA]
    M6[consult - matching]
    M7[prescriptions & records]
    M8[payments & payouts]
    M9[reviews]
    M10[notifications]
    M11[search sync]
  end
  GW --> Backend

  RT[Realtime service - WebSocket chat + presence + queue updates]
  GW --> RT
  VID[Video - WebRTC via vendor first: 100ms / Agora / Twilio]

  PG[(PostgreSQL + PostGIS)]
  RED[(Redis - locks, presence, cache)]
  Q[(Queue - Redis Streams / RabbitMQ, Kafka later)]
  S3[(Object storage - Rx, reports)]
  OS[(OpenSearch / Elasticsearch - phase 2; Postgres FTS + PostGIS first)]

  Backend --> PG & RED & Q & S3
  M11 --> OS
  RT --> RED
  Q --> M10
  M10 --> EXT[WhatsApp BSP, SMS, FCM, Email]
  M8 --> PGW[Razorpay / Cashfree - payments + payouts]
  M2 --> ABDM[ABDM sandbox - ABHA, HPR, HFR]
```

**Why these choices**
- PostGIS gives "doctors within 5 km" without Elasticsearch on day 1.
- Video via a vendor first — building an SFU is a project of its own; swap later if cost demands.
- WhatsApp is the #1 channel in India for reminders and queue updates.
- ABDM's **HPR** (Health Professional Registry) helps verify doctors; **HFR** for facilities; **ABHA** for patient records.

## 3. Key flows

### 3.1 Slot booking with hold (prevents double booking)
1. Patient opens slots → generated from template − blocks − bookings (cached in Redis per doctor-clinic-day).
2. Tap slot → `SET hold:{dc}:{ts} {userId} NX EX 300`.
3. Pay deposit / confirm → DB insert with unique partial index `(doctor_clinic_id, start_at) WHERE status IN ('held','confirmed')`.
4. Release Redis hold, invalidate cache, emit `appointment.confirmed`.

### 3.2 Live queue (our biggest differentiator)
```mermaid
sequenceDiagram
  participant R as Reception app
  participant Q as Queue module
  participant RT as Realtime
  participant P as Patient
  R->>Q: doctor started session (actual start 10:20, planned 10:00)
  R->>Q: walk-in added (token 7)
  R->>Q: patient #3 done (took 11 min)
  Q->>Q: recompute ETA = now + Σ(avg consult time × people ahead) + delay
  Q->>RT: push new ETA per waiting patient
  RT->>P: "You're #4, ETA 11:05. Leave by 10:45"
  Q->>P: WhatsApp if ETA shifts > 15 min
```
- Average consult time learned per doctor (rolling median).
- Works even for clinics using tokens instead of slots.

### 3.3 Hybrid care
- Online consult → doctor taps "needs in-person exam" → suggests own clinic slots → patient books; online fee is adjusted against the visit fee (configurable).
- In-clinic visit → follow-up auto-offered as online video at day X.
- One **care timeline** per patient-doctor pair (notes, Rx, reports, chats) across both modes.

### 3.4 Instant consult matching
- Eligible = specialty ∧ online ∧ verified ∧ language ∧ load < limit.
- Offer to top 3 by (rating, response time, fairness rotation) → 45s → next 5 → widen → refund after SLA (e.g. 10 min).
- Follow-ups within the window route back to **the same doctor**.

### 3.5 Ranking (transparent)
`score = relevance × distance_decay × availability_soon × quality(on-time %, completion %, verified reviews) × profile_completeness`
- Sponsored results in a separate, labelled strip. Never mixed with organic.
- Show "why this doctor" chips: "Usually on time", "Available today", "Speaks Kannada".

## 4. Core tables (first cut)

```
users(id, phone, email, role, created_at)
patient_profiles(id, user_id, name, dob, gender, relation, abha_id)
doctors(id, user_id, name, reg_no, council, hpr_id, verified_status, experience_yrs, languages[])
specialties(id, name) ; doctor_specialties(doctor_id, specialty_id)
clinics(id, name, address, geo POINT, hfr_id, phone)
doctor_clinics(id, doctor_id, clinic_id NULL, mode {in_clinic, video, audio, home}, fee, slot_minutes, booking_type {slot, token})
schedule_templates(id, doctor_clinic_id, weekday, start_time, end_time, valid_from, valid_to)
schedule_blocks(id, doctor_clinic_id, start_at, end_at, reason)
appointments(id, doctor_clinic_id, patient_profile_id, start_at, end_at, mode, status, token_no, source {app, walk_in, phone}, deposit_paid, created_at)
queue_sessions(id, doctor_clinic_id, date, actual_start, avg_consult_sec, current_token)
consult_sessions(id, appointment_id, type {instant, scheduled}, rtc_room_id, started_at, ended_at, followup_until)
messages(id, consult_session_id, sender_id, body, media_url, created_at)
prescriptions(id, appointment_id, diagnosis, items JSONB, advice, pdf_url, signed_at)
payments(id, appointment_id, amount, status, gateway_ref) ; ledger_entries(...) ; payouts(...)
reviews(id, appointment_id UNIQUE, rating, text, wait_minutes_reported, status)
notifications(id, user_id, channel, template, payload, status, idempotency_key)
audit_logs(id, actor_id, action, entity, entity_id, at)
```

## 5. Compliance checklist (India)
- **Telemedicine Practice Guidelines 2020** — doctor identity shown, patient consent, prescribing limits (List O/A/B drugs), records retained.
- **DPDP Act 2023** — explicit consent, purpose limitation, data deletion on request, breach reporting.
- **NMC / state council** registration verified before going live (HPR where possible).
- Encrypt health data at rest; access audit log on every record view; staff can't browse records without a reason code.
- GST on platform fees; TDS on doctor payouts.

## 6. Roadmap

| Phase | Scope | Rough time (small team: 3–4 devs) |
|---|---|---|
| **MVP (P0)** | OTP login, family profiles, doctor onboarding + manual verification, schedules, in-clinic slot/token booking, reception app with walk-ins, **live queue ETA**, scheduled video consult (vendor), e-Rx PDF, Razorpay, WhatsApp/SMS reminders, basic search (PostGIS) | 10–14 weeks |
| **Phase 2** | Instant consult matching, hybrid online↔offline conversion, verified reviews + on-time score, deposits/no-show handling, payouts automation, SEO pages, vernacular UI | +8–10 weeks |
| **Phase 3** | ABDM (ABHA linking, record sharing), care plans for chronic patients, lab-test partners, subscriptions, OpenSearch | +10–12 weeks |
| **Phase 4** | Home visits, insurance/corporate, clinic billing/EMR depth, analytics for doctors | ongoing |

## 7. Open decisions for us
1. ~~Backend + database~~ — **decided**: FastAPI + PostgreSQL/PostGIS + Redis. Web portals first, mobile apps later. See [05-tech-stack.md](05-tech-stack.md).
2. Frontend framework for the three web portals — pending.
3. Video vendor: 100ms (preferred) vs Agora — confirm INR pricing.
4. Launch city + 2–3 specialties to seed supply (e.g. dentistry, dermatology, paediatrics in one city).
5. Monetisation at launch: free for doctors + small patient convenience fee, or flat doctor subscription.
