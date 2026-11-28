# 03 — Practo: Pros, Cons and the Gaps We Can Fill

## 1. Pros (what Practo does well — we must match these)

| # | Strength | Why it matters |
|---|---|---|
| 1 | **Two-sided lock-in via clinic software (Ray/Insta)** | Real availability from the clinic's own calendar; doctors can't easily leave |
| 2 | **Huge verified doctor database** | Lakhs of profiles across cities — the first thing a patient checks |
| 3 | **SEO dominance** | "best dentist in <locality>" lands on Practo; free acquisition |
| 4 | **Both online and offline** in one app | Patient chooses mode; same doctor can do both |
| 5 | **Instant consult in minutes** | Works at 2 AM, no need to pick a doctor |
| 6 | **Full-stack** — labs, medicines, records, surgery, insurance | One app for the full care journey; more revenue per user |
| 7 | **Brand trust** | Oldest, best-known name in Indian health-tech |
| 8 | **Simple UX** — OTP login, 3-tap booking, reminders | Low friction |
| 9 | **Family profiles & subscriptions** | Household-level retention |
| 10 | **Compliance maturity** | Telemedicine guidelines, e-Rx format, doctor verification |

## 2. Cons (where Practo is weak — from public patient & doctor complaints)

### Patient-side problems
1. **Confirmed booking ≠ real appointment.** For clinics not on Ray, the slot is just a request; patients reach the clinic and find long queues, or the clinic never got the booking.
2. **No live queue / wait-time info.** You book 5:30, you're seen at 7:15. No "you're 6th in line, doctor running 40 min late".
3. **Paid ranking hurts trust.** Promoted / Prime doctors appear above better-reviewed ones. In 2016, doctor associations publicly protested Practo's paid-listing model; perception of "pay for rank" persists.
4. **Review quality.** Reviews are mostly positive, hard to tell real signal; concerns about filtered negative reviews.
5. **Instant consult = random doctor.** Quality varies, short chat answers, no continuity with the same doctor next time.
6. **Follow-up and chronic care is weak.** Diabetes, thyroid, pregnancy, mental health need ongoing plans, not one-off chats.
7. **Refund & support friction.** Refund delays and bot-heavy support are common complaints.
8. **Prices aren't always transparent** — consult fee vs extra procedure fees at clinic.
9. **English-first, metro-first.** Weak in tier-2/3 towns, vernacular languages, low-literacy and voice users.
10. **Records are siloed** — your reports from a non-Practo lab/hospital don't flow in easily; limited ABDM-based sharing.

### Doctor-side problems
1. **Feels expensive** — SaaS + paid listing + commission; small clinics feel squeezed.
2. **Platform owns the patient** — doctors feel Practo redirects their own patients to competing doctors / its own consult.
3. **Online consult payouts are low** per consult; heavy volume-pressure.
4. **No-shows** — free bookings mean patients book multiple doctors and don't show; no deposit.
5. **Ray is heavy for small clinics** — single-doctor clinics want something WhatsApp-simple.
6. **Little control over reviews and ranking logic.**

### Business / structural
- Many verticals launched and shut/reworked (pharmacy, fitness, some international markets) — focus problem.
- Strong competition: Apollo 24|7, Tata 1mg, MFine (pivoted), Eka Care, PharmEasy, hospital chains' own apps, and Google Maps + WhatsApp (the "real" competitor for small clinics).

## 3. Gaps → our opportunities

| Gap in Practo | What we build | Priority |
|---|---|---|
| Booking not synced with walk-ins | **Lightweight doctor/receptionist app** (one-tap walk-in add, token system) so *all* patients sit in one queue — free for small clinics | P0 |
| No live wait time | **Live queue tracking**: "You are #4, ETA 6:10 PM, leave home in 20 min" — push + WhatsApp | P0 |
| Online vs offline are separate worlds | **Hybrid care**: same doctor, start online, convert to in-clinic visit (or reverse), shared notes, credit the fee | P0 |
| Pay-for-rank distrust | **Transparent ranking** — clearly labelled "Sponsored", never mixed in organic; publish ranking factors | P0 |
| Fake/soft reviews | Reviews only from completed visits, show wait-time accuracy & on-time score (computed, not opinion) | P1 |
| No-shows | Small refundable **booking deposit** (adjusted in fee) + smart reminders + auto-release of slot | P1 |
| Random doctor in instant consult | **"My doctor" continuity** — follow-ups route to the same doctor; care team per patient | P1 |
| Weak chronic care | **Care plans**: periodic check-ins, vitals logging, medicine reminders, auto-scheduled follow-ups | P2 |
| Metro / English only | **Vernacular + voice + WhatsApp booking** (Hindi, Kannada, Tamil, Telugu, Urdu…) | P1 |
| Siloed records | **ABDM integration** (ABHA ID, consent-based record sharing via HIP/HIU) | P1 |
| Expensive for doctors | Free tier for solo doctors, low flat commission, doctor owns their patient list & can export it | P0 |
| Poor support | Human support SLA for consult issues, instant auto-refund rules | P1 |
| Home visits / elderly | Home-visit doctor/nurse booking as a third mode | P2 |
| Rural reach | Assisted tele-consult from partner kiosks / pharmacies | P3 |

**Positioning in one line:**
> Practo is "find a doctor". We are "**get seen on time, by the right doctor, online or in person — and stay with them**."

Continue → [04-our-platform-design.md](04-our-platform-design.md)
