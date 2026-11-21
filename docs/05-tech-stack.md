# 05 — Tech Stack Decision

**Scope right now:** web only — three portals with separate logins:
1. **Patient portal**: search doctors, book in-clinic or online consults, live queue, prescriptions.
2. **Doctor portal**: schedule, appointments, queue, online consults, prescriptions.
3. **Admin / clinic dashboard**: doctor verification, clinics, staff, bookings, payments, reports.

Native mobile apps (Flutter) come later and will use the same backend API.

## Decided

| Layer | Choice | Why |
|---|---|---|
| **Backend API** | **Python 3.12 + FastAPI** (modular monolith) | Async, fast, automatic OpenAPI docs that the frontend and future mobile apps can use |
| ORM / migrations | SQLAlchemy 2 (async) + asyncpg + Alembic | Mature, typed, works well with FastAPI |
| **Database** | **PostgreSQL 16** + PostGIS + pg_trgm | Strict transactions (no double booking, correct payments), PostGIS for "doctors within 5 km", pg_trgm + full-text for name/specialty search, JSONB for prescriptions |
| Cache, slot holds, presence, pub/sub | **Redis 7** | `SET NX EX` slot holds, online-doctor presence, live queue fan-out |
| Background jobs | **arq** (async, on Redis) | Reminders, ETA updates, payouts, PDF generation, with retries |
| Realtime | FastAPI WebSockets + Redis pub/sub | Live queue ETA, consult chat |
| Auth | Own auth: phone OTP / email + password, JWT (access + refresh), **role-based** (`patient`, `doctor`, `clinic_admin`, `super_admin`) | Each portal only accepts its own roles |
| Video consult | 100ms (preferred) or Agora | India servers, web SDKs; confirm INR pricing |
| Payments | Razorpay (Payments + Route for doctor payouts) | UPI first |
| SMS / OTP | MSG91 | DLT-registered templates |
| WhatsApp | Meta WhatsApp Cloud API or a partner (Gupshup / Interakt) | Reminders, queue updates |
| Email | Resend or Amazon SES | Transactional email |
| Prescription PDF | reportlab | Pure Python |
| File storage | AWS S3 Mumbai (ap-south-1), private + signed URLs | Health files stay in India |
| Monitoring | Sentry + uptime monitor | |
| Quality | ruff, mypy, pytest; eslint + vitest on the frontend | Tests run in CI |

## Frontend — decided

| Part | Choice |
|---|---|
| Framework | **Next.js 15 (App Router) + TypeScript**, one app with three portals: `/` patient, `/doctor`, `/admin` |
| Styling | Tailwind CSS 4.1 with our own components (no UI kit), brand green `#10783d` on white |
| Data | TanStack Query; `/api/*` proxied to FastAPI so auth cookies stay first-party and httpOnly |
| Fonts | Bricolage Grotesque (display), Geist (text), Geist Mono (tokens and numbers) |

Tailwind is pinned to 4.1.x because 4.3 needs Node 20.19+; this machine has Node 20.18.

## Hosting plan

| Stage | Setup |
|---|---|
| Development / internal pilot (no real patient data) | Docker Compose: Nginx → frontend, FastAPI, worker, Postgres, Redis |
| **Before real patients** | Managed PostgreSQL in an Indian region (e.g. AWS RDS Mumbai) with automatic backups, point-in-time restore and encryption |
| Scale-up | Containers on AWS ECS (or multiple VMs behind a load balancer), managed Redis |

## Not choosing (and why)

| Option | Why not |
|---|---|
| MySQL | Weaker geo search and JSON support; no advantage for this product |
| MongoDB | Bookings, slots and payments need strict relational consistency |
| Microservices + Kafka | Too much ops for a small team; a modular monolith + Redis covers the MVP |
| Elasticsearch | Postgres covers MVP search; add when ranking/queries outgrow it |
| Self-hosted video | Months of work; revisit only if vendor cost gets high |
