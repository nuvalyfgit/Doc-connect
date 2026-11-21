<p align="center">
  <img src="docs/screenshots/banner.svg" alt="NuvaLyf DocConnect: skip the waiting room, not the doctor" width="100%">
</p>

<p align="center">
  <a href="https://docconnect-eight.vercel.app"><img src="https://img.shields.io/badge/LIVE%20DEMO-docconnect--eight.vercel.app-c9f26b?style=for-the-badge&labelColor=042616" alt="Live demo"></a>
  <a href="docs/NuvaLyf-DocConnect-User-Manual.pdf"><img src="https://img.shields.io/badge/USER%20MANUAL-PDF-10783d?style=for-the-badge&labelColor=042616" alt="User manual"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/FastAPI-10783d?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Next.js%2015-042616?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js">
  <img src="https://img.shields.io/badge/TypeScript-10783d?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/PostgreSQL-042616?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Tailwind%204-10783d?style=flat-square&logo=tailwindcss&logoColor=white" alt="Tailwind">
</p>

---

### 🎟️ Take a token. This README won't take long.

You booked for 5:30. It's 7:15. You've read every poster in the waiting room twice, including the one about hand-washing.

**DocConnect ends that.** Patients book verified doctors, in the clinic or on video, and watch their place in line move in real time. The app tells you *when to leave home*. Doctors run their whole day from one screen. Clinics see the whole floor.

> **Now serving:** a healthcare app that respects your time. 🟢

---

## 🚪 Three doors, one platform

| | Who | What they get | Door |
|:-:|---|---|---|
| 🧑‍🤝‍🧑 | **Patients** | Search by symptom, book for the whole family, live ticket with ETA, QR check-in, waitlist, prescriptions | [`/login`](https://docconnect-eight.vercel.app/login) |
| 🩺 | **Doctors** | Live queue with one-tap “call next”, running-late broadcast, prescription writer, schedule, their own 0% commission link | [`/doctor/login`](https://docconnect-eight.vercel.app/doctor/login) |
| 🏥 | **Clinics & admins** | Live floor overview, doctor verification, bookings, clinics, patients | [`/admin/login`](https://docconnect-eight.vercel.app/admin/login) |

<sub>Demo accounts: `patient@`, `doctor@`, `clinic@`, `admin@docconnect.dev`. The password is shared privately.</sub>

---

## 🔥 The good stuff (a.k.a. things Practo doesn't do)

<table>
<tr>
<td width="50%" valign="top">

### ⏱️ Live queue ETAs
Not “your slot is 5:30”. More like **“you're 4th, you'll be seen at 5:52, leave home at 5:32.”** Uses each doctor's *real* consult time and counts walk-ins too.

</td>
<td width="50%" valign="top">

<img src="docs/screenshots/07-live-ticket.jpg" alt="Patient live ticket">

</td>
</tr>
<tr>
<td valign="top">

<img src="docs/screenshots/12-queue.jpg" alt="Doctor live queue">

</td>
<td valign="top">

### 🛫 A departure board for doctors
Big flip-board “Now serving”. One tap finishes the current patient and calls the next, and **every ETA in the line updates.** Walk-ins join the same line as W1, W2…

</td>
</tr>
<tr>
<td valign="top">

### 📺 Waiting-room TV + QR check-in
Throw `/tv/1` on the clinic TV. Token numbers only, **never names.** Patients scan the QR to check in or grab a walk-in token, then go get chai.

</td>
<td valign="top">

<img src="docs/screenshots/18-tv.jpg" alt="Waiting-room TV">

</td>
</tr>
<tr>
<td valign="top">

<img src="docs/screenshots/16-tools.jpg" alt="Clinic tools">

</td>
<td valign="top">

### 💸 The doctor's own link: 0% commission
`/dr/kavya-rao` shows one doctor and nobody else. Bookings through it are **commission-free**. Plus a QR, WhatsApp sharing, and a **Download CSV** button, because patients belong to doctors, not platforms.

</td>
</tr>
</table>

**And also:** 📣 *running late* broadcast (one tap tells the whole line) · 🔔 waitlist that pings you when a slot frees up · 🛡️ doctors verified before they go live · ⭐ reviews only from real, completed visits · 🏷️ “why this doctor” ranking, **no paid placement** · 👨‍👩‍👧 one account for the whole family · ℞ printable prescriptions.

---

## 🖼️ The rest of the gang

| Home | Admin overview |
|---|---|
| <img src="docs/screenshots/01-home.jpg" alt="Home page"> | <img src="docs/screenshots/21-admin-overview.jpg" alt="Admin overview"> |

Full tour with every screen: **[📘 User manual (PDF)](docs/NuvaLyf-DocConnect-User-Manual.pdf)**

---

## 🧪 Run it on your laptop

```bash
# 1. backend (http://localhost:8000)
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt      # macOS/Linux: .venv/bin/python
.venv\Scripts\python -m app.seed                              # demo doctors, clinics, a live queue
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

```bash
# 2. frontend (http://localhost:3000), in a second terminal
cd frontend
npm install
npm run dev
```

No Postgres? No problem. Locally it falls back to SQLite. Want the real thing? `docker compose up -d` in `backend/` and set `DATABASE_URL` (see `backend/.env.example`).

```bash
# 3. tests
cd backend && .venv\Scripts\python -m pytest -q
```

---

## 🏗️ How it's wired

```
Browser ──► Next.js (Vercel) ──/api/*──► FastAPI (Render) ──► PostgreSQL
              3 portals, 1 app            JWT per portal          slots · queue · Rx
              httpOnly cookies            (patient/doctor/admin)
```

```
docconnect/
├── backend/     FastAPI · SQLAlchemy 2 (async) · slot engine · live-queue ETA · seed data · tests
├── frontend/    Next.js 15 · TypeScript · Tailwind 4 · TanStack Query · our own UI kit
├── docs/        Practo teardown · system design · roadmap · user manual
├── render.yaml  one-click backend + database on Render
└── DEPLOY.md    step-by-step deploy guide (Render + Vercel)
```

**Design notes:** one brand green `#10783d` on white, a single lime spark `#c9f26b` on dark green, *Bricolage Grotesque* for the shouting, *Geist* for the talking, *Geist Mono* for tokens. The clinic token ticket (notched edges, dashed perforation) is the whole visual language.

---

## 🗺️ What's next

- [x] Live queue, walk-ins, QR check-in, clinic TV
- [x] Delay broadcast, waitlist alerts, doctor's own link
- [ ] WhatsApp + SMS updates (the inbox is ready, the pipes aren't)
- [ ] Real video calls (100ms / Agora)
- [ ] Razorpay payments + no-show deposits
- [ ] Phone OTP login
- [ ] ABHA / ABDM health records, care plans, Indian languages

Full plan: [docs/06-feature-roadmap.md](docs/06-feature-roadmap.md) · Deploy guide: [DEPLOY.md](DEPLOY.md)

---

<p align="center">
  <b>Built in India, for Indian clinics.</b><br>
  <sub>Made with ☕ and a deep, personal grudge against waiting rooms.</sub><br><br>
  <img src="frontend/public/brand/nuvalyf-on-light.png" alt="NuvaLyf" height="40">
</p>
