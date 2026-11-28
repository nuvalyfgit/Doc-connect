# 02 — Practo-style System Design (how it works under the hood)

> Practo has not published its full internal architecture. This is a **reconstructed reference design** — how a platform with Practo's features *must* work at its scale (crores of patients, lakhs of doctors). Some public engineering talks mention Java/Python services, MySQL, Elasticsearch, Kafka/queues and AWS; treat specifics as indicative, not exact.

## 1. High-level architecture

```mermaid
flowchart TB
  subgraph Clients
    PA[Patient App - Android/iOS]
    PW[Patient Web]
    DA[Doctor App]
    CS[Clinic Software - Ray / HMS]
    AD[Admin / Ops Console]
  end

  GW[API Gateway + Auth + Rate limit]
  CDN[CDN - images, static, SEO pages]

  PA & PW & DA & CS & AD --> GW
  PW --> CDN

  subgraph Core Services
    US[User & Identity]
    PRV[Provider Service - doctors, clinics, verification]
    SRCH[Search & Discovery]
    SCH[Scheduling & Slots]
    BK[Booking / Appointment]
    CON[Consult Service - online]
    MAT[Matching / Routing]
    RTC[Chat + Video]
    RX[Prescription & EMR]
    PAY[Payments, Wallet, Payouts]
    REV[Reviews & Ratings]
    NOT[Notifications]
    LAB[Labs & Diagnostics]
    MED[Pharmacy Orders]
    SUB[Subscriptions / Plans]
    INS[Insurance & Corporate]
    ADS[Promoted Listings / Ads]
  end

  GW --> US & PRV & SRCH & SCH & BK & CON & RX & PAY & REV & LAB & MED & SUB & INS & ADS
  CON --> MAT --> RTC

  BUS[(Event Bus - Kafka)]
  BK & CON & PAY & RX & REV & PRV --> BUS
  BUS --> NOT & SRCH & AN[Analytics / Data Lake] & ADS

  subgraph Data
    RDB[(Relational DB - MySQL/Postgres)]
    ES[(Elasticsearch - search + geo)]
    RD[(Redis - slot locks, cache, presence)]
    OBJ[(Object Storage - S3: reports, Rx PDFs, images)]
    DW[(Warehouse)]
  end

  US & PRV & SCH & BK & CON & RX & PAY & REV --> RDB
  SRCH --> ES
  SCH & MAT & RTC --> RD
  RX & LAB --> OBJ
  AN --> DW

  EXT1[SMS / WhatsApp / Email / Push providers]
  EXT2[Payment gateway - Razorpay/PayU etc.]
  EXT3[Video infra - WebRTC SFU / vendor]
  EXT4[Medical council registries, ABDM]
  NOT --> EXT1
  PAY --> EXT2
  RTC --> EXT3
  PRV --> EXT4
```

## 2. Service-by-service

### 2.1 User & Identity
- Login by **mobile OTP** (primary in India), optional email/Google.
- One account → many **family profiles** (patient ≠ account holder).
- Roles: patient, doctor, clinic staff (receptionist, admin), ops, partner.
- JWT access + refresh tokens; device binding for doctor app.

### 2.2 Provider Service
- Entities: `Doctor`, `Clinic/Facility`, `DoctorClinic` (a doctor practices at many clinics, with different fees & timings at each), `Specialty`, `Qualification`, `Service` (procedures).
- **Verification workflow**: submitted → docs uploaded → registration checked against council → approved/rejected. Verified badge.
- Profile completeness score feeds ranking.

### 2.3 Search & Discovery
- Elasticsearch index of doctor-at-clinic documents: specialty, symptoms→specialty mapping, geo-point, fees, languages, gender, rating, recommendation %, next available slot, experience, promoted flag.
- Query understanding: "tooth pain" → Dentist; "Dr Sharma ortho" → name + specialty; locality autocomplete.
- **Ranking** = relevance × distance × availability × quality (rating, response rate, profile completeness) × commercial boost (paid listings).
- Huge **SEO** surface: static pages like `/bangalore/dermatologist/indiranagar` drive most organic traffic. Pre-rendered and cached at CDN.
- Search index updated by events (slot changes, profile edits, reviews).

### 2.4 Scheduling & Slots (the hardest part)
- Doctor defines **schedule templates** per clinic: e.g. Mon–Sat 10:00–13:00, slot 15 min; Sun off.
- **Exceptions**: leaves, holidays, ad-hoc blocks, emergency cancel.
- Slots are **generated** from template minus bookings minus blocks (often lazily, for next N days).
- Two booking models:
  - **Fixed slot** (10:15, 10:30…)
  - **Token / queue** (clinic gives token #12, time is an estimate) — very common in India.
- Sources of truth conflict: online bookings vs walk-ins vs phone bookings at the clinic. Practo solves this by owning the clinic software (Ray) so all go to one calendar. Clinics *not* on Ray → availability is a guess → "confirmed" bookings that the clinic doesn't know about.
- **Concurrency**: when two patients tap the same slot:
  1. Redis `SET slot:{doctorClinic}:{start} NX EX 300` → short hold while patient confirms/pays.
  2. DB unique constraint on (doctor_clinic_id, slot_start, status=active) as the final guard.
  3. Hold expires → slot returns to pool.

### 2.5 Booking / Appointment
State machine:

```mermaid
stateDiagram-v2
  [*] --> Held
  Held --> Confirmed: confirm / payment ok
  Held --> Expired: timeout
  Confirmed --> Rescheduled
  Rescheduled --> Confirmed
  Confirmed --> CancelledByPatient
  Confirmed --> CancelledByDoctor
  Confirmed --> CheckedIn: at clinic
  CheckedIn --> InConsultation
  InConsultation --> Completed
  Confirmed --> NoShow
  Completed --> [*]
```
- Every transition emits an event → notifications, search availability refresh, analytics, review request.
- Reminders: T-24h, T-2h; post-visit feedback at T+few hours.

### 2.6 Online Consult + Matching
- **Instant consult queue** per specialty. Doctors toggle "online" → presence in Redis with heartbeat.
- Matching: broadcast to N eligible doctors (specialty, language, load, rating) → first accept wins; timeout → widen pool → refund if nobody accepts within SLA.
- **Scheduled video consult**: same slot engine as offline, with `mode=video`.
- Chat: WebSocket service, messages persisted, media to object storage. Video: WebRTC via an SFU (self-hosted like mediasoup/Janus or vendor like Twilio/Agora/100ms).
- Consult closes → follow-up window open for X days (chat only).

### 2.7 Prescription & EMR
- Structured Rx: diagnosis, medicines (from a drug master), dosage, duration, advice, tests, follow-up date.
- Rendered as signed PDF with doctor reg. no.; stored in object storage, linked to patient record.
- Clinic software holds full EMR (vitals, history, notes, files).
- Rx → one-tap order medicines / book tests (cross-sell).

### 2.8 Payments
- Payment gateway (UPI, cards, netbanking, wallets).
- Patient pays platform → platform holds → **payouts** to doctors on a cycle (weekly), minus commission, with TDS/GST handling.
- Refund engine: auto refunds for no-response consults, doctor cancellations.
- Ledger (double-entry) for every money movement — needed for reconciliation.

### 2.9 Reviews
- Only after a completed appointment/consult (verified review).
- Moderation pipeline (profanity, PII, defamation, fake-review signals).
- Aggregates: recommendation %, wait-time rating, "patient stories" count.

### 2.10 Notifications
- Channels: SMS, WhatsApp, push, email, in-app.
- Template service + provider fallback (if WhatsApp fails → SMS).
- Event-driven from the bus, with idempotency keys so no duplicate SMS.

## 3. Key non-functional requirements

| Concern | How a Practo-scale system handles it |
|---|---|
| Scale | Read-heavy search → ES + CDN caching; write-heavy only around slots/booking |
| Availability | Booking & consult must be ~99.9%; search can degrade gracefully |
| Consistency | Strong for slots & payments; eventual for search, ratings |
| Latency | Search < 300 ms; consult match < 2 min |
| Security / privacy | Health data encrypted at rest + in transit, role-based access, audit logs. Practo faced a data-handling controversy in 2016 (patient records allegedly accessible to its staff) — privacy is a real brand risk |
| Compliance (India) | Telemedicine Practice Guidelines 2020, DPDP Act 2023, IT Act, ABDM (ABHA health ID) standards, GST/TDS on payouts |
| Observability | Tracing across booking flow, funnel metrics (search → profile → slot → booked) |

## 4. Core data model (simplified)

```mermaid
erDiagram
  ACCOUNT ||--o{ PATIENT_PROFILE : has
  DOCTOR ||--o{ DOCTOR_CLINIC : practices_at
  CLINIC ||--o{ DOCTOR_CLINIC : hosts
  DOCTOR_CLINIC ||--o{ SCHEDULE_TEMPLATE : defines
  DOCTOR_CLINIC ||--o{ SLOT_BLOCK : blocks
  DOCTOR_CLINIC ||--o{ APPOINTMENT : receives
  PATIENT_PROFILE ||--o{ APPOINTMENT : books
  APPOINTMENT ||--o| CONSULT_SESSION : "if online"
  APPOINTMENT ||--o| PRESCRIPTION : produces
  APPOINTMENT ||--o| PAYMENT : paid_by
  APPOINTMENT ||--o| REVIEW : rated_by
  DOCTOR ||--o{ SPECIALTY_MAP : has
  PAYMENT ||--o{ LEDGER_ENTRY : records
  DOCTOR ||--o{ PAYOUT : receives
```

Continue → [03-practo-pros-cons.md](03-practo-pros-cons.md)
