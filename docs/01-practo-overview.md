# 01 — Practo: What It Is and How It Works

> Working name for our project: **DocConnect** (placeholder, rename any time).
> Note: this is built from public knowledge of Practo up to 2026. Pricing, feature names and partner details change often — verify anything commercial before relying on it.

## 1. Company snapshot

| Item | Detail |
|---|---|
| Founded | 2008, Bengaluru, India (Shashank ND, Abhinav Lal) |
| Started as | Clinic management software (**Practo Ray**) — not as a marketplace |
| Then became | Doctor discovery + appointment booking marketplace (~2012 onward) |
| Today | A "full-stack" health platform: discovery, booking, online consult, lab tests, medicines, records, surgery care, corporate health, hospital software |
| Markets | Mainly India; earlier expansions to Singapore, Philippines, Indonesia, Brazil (largely scaled back) |
| Key acquisitions (public) | Qikwell (queue/appointment mgmt), Insta Health (hospital management software), Fitho, Genii, and others |

**Key insight:** Practo's real moat is that it sits on *both* sides — it sells the clinic software doctors use to run their day (calendar, billing, EMR), and that same software feeds real-time slot availability into the patient app. That is how "Book now at 5:30 PM" works for an offline clinic.

## 2. Who uses it (the actors)

```mermaid
flowchart LR
  P[Patient / Family] -->|search, book, consult, pay| PL((Practo Platform))
  D[Doctor] -->|profile, calendar, consults, Rx| PL
  C[Clinic / Hospital front desk] -->|Ray / Insta software: queue, billing| PL
  L[Lab partners] -->|tests, sample pickup, reports| PL
  PH[Pharmacy partners] -->|medicine orders| PL
  I[Insurers / Corporates] -->|plans, wellness, OPD cover| PL
  A[Practo Ops / Support] -->|verification, moderation, refunds| PL
```

## 3. Product surfaces

### Patient side (app + web)
1. **Find a doctor** — search by specialty, symptom, doctor name, clinic, locality. Filters: fees, experience, gender, availability today, rating, "patient stories".
2. **Book in-clinic appointment** — pick clinic → date → time slot → confirm (usually pay at clinic; some prepaid).
3. **Online consultation** — two modes:
   - *Instant consult*: pick a specialty / describe problem, pay a fixed fee, platform assigns an available doctor within minutes (chat → audio/video).
   - *Book a specific doctor online*: scheduled video consult with a chosen doctor.
   - Typically includes a **free follow-up chat window** (around 7 days) after the consult.
4. **Lab tests** — book packages, home sample collection, digital reports.
5. **Medicines** — order (via partners; this vertical has been reworked several times).
6. **Health records** — prescriptions, reports, consult history stored in the app.
7. **Practo Plus / membership plans** — subscription with discounted/free consults for the family.
8. **Surgery care (Practo Care)** — end-to-end help for elective surgeries (cataract, piles, etc.) with partner hospitals, insurance paperwork, pickup/drop.
9. **Reviews / "Patient Stories"** — feedback after visits, shown as recommendation % and text.

### Doctor / clinic side
1. **Practo Profile** — free public listing: qualifications, registration number, clinics, fees, timings, photos.
2. **Practo Ray** — cloud clinic software: calendar, patient records (EMR), prescriptions, billing, SMS reminders, inventory, reports.
3. **Insta by Practo** — hospital management system (HMS) for larger hospitals.
4. **Practo Prime / promoted listings** — paid visibility in search for a locality+specialty (this is the controversial one, see cons).
5. **Online consult (doctor app)** — doctor goes "online", receives consult requests, chats/calls, writes e-prescription, gets paid per consult.
6. **Practo Reach / ads** (historically) — marketing to patients.

### Enterprise side
- **Corporate health / Practo Drive** — employee OPD and consult benefits.
- **Insurance partnerships** — OPD cover, cashless consults.

## 4. How the money flows (business model)

| Revenue stream | Who pays | How |
|---|---|---|
| SaaS (Ray, Insta) | Clinics / hospitals | Monthly / annual subscription |
| Paid listings (Prime, ads) | Doctors / clinics | Pay for top placement & leads in an area |
| Online consult commission | Patient pays, Practo keeps a cut | Fixed fee per consult, doctor gets a share |
| Subscriptions (Plus) | Patients / families | Annual membership |
| Lab tests / diagnostics | Patient pays | Margin / commission from lab partners |
| Pharmacy | Patient pays | Margin / commission |
| Surgery care | Patient / insurer | Commission from partner hospitals |
| Corporate / insurance | Companies, insurers | B2B contracts per employee / per member |

**Important:** in-clinic appointment booking itself is basically **free** for the patient and doctor. It is the funnel. Money comes from software, visibility and adjacent services.

## 5. Patient journeys

### 5a. Offline (in-clinic) booking

```mermaid
sequenceDiagram
  participant Pt as Patient
  participant App as Practo App
  participant S as Search
  participant Sch as Scheduling
  participant Ray as Clinic Software (Ray)
  participant N as Notifications
  Pt->>App: search "dermatologist near Indiranagar"
  App->>S: query (specialty, geo, filters)
  S-->>App: ranked doctors + next available slots
  Pt->>App: pick doctor, clinic, slot 5:30 PM
  App->>Sch: hold slot (short lock)
  Sch->>Ray: write appointment into clinic calendar
  Ray-->>Sch: confirmed
  Sch-->>App: booking confirmed
  N->>Pt: SMS / push / WhatsApp confirmation + reminder
  Note over Ray: front desk sees it, marks check-in, consult, bill
  N->>Pt: after visit: feedback request
```

### 5b. Instant online consult

```mermaid
sequenceDiagram
  participant Pt as Patient
  participant App as Practo App
  participant Pay as Payments
  participant M as Matching Engine
  participant Dr as Doctor App
  participant RTC as Chat/Video
  Pt->>App: choose "Skin & Hair", describe problem
  App->>Pay: pay fixed fee
  Pay-->>App: success
  App->>M: create consult request
  M->>Dr: offer to available, online, verified doctors
  Dr-->>M: accept (first come / ranked)
  M-->>App: doctor assigned
  Pt->>RTC: chat, share photos, audio/video call
  Dr->>App: e-prescription (PDF, signed)
  App-->>Pt: Rx in records, follow-up window opens (≈7 days)
  Pay->>Dr: payout (minus commission) on settlement cycle
```

## 6. Trust & safety mechanisms Practo uses
- **Doctor verification** — medical registration number checked against state medical council / NMC records, ID & degree proof.
- **Review moderation** — reviews tied (mostly) to bookings; moderation team; doctors can respond.
- **e-Prescriptions** follow India's **Telemedicine Practice Guidelines (2020)** — doctor name, reg no., restrictions on drugs that can be prescribed online.
- **Refund policy** for consults where doctor doesn't respond.

Continue → [02-practo-system-design.md](02-practo-system-design.md)
