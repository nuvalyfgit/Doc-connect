# 06 — Feature Roadmap: How NuvaLyf DocConnect Beats Practo

Practo's core is "find a doctor and book a slot". Every serious competitor (Apollo 24|7, Tata 1mg, Eka Care, hospital apps) copies that. We win on what happens **after** booking: the wait, the visit, the follow-up, and on being fair to doctors.

## A. Already built (our edge today)

| Feature | Why Practo users feel the gap |
|---|---|
| **Live queue ETA** with "leave home at" | Practo shows a slot time, not when you'll actually be seen |
| **Walk-ins in the same line** as online bookings | Clinic walk-ins make online slot times fiction |
| **Real consult-time ETA** (doctor's median, not slot length) | ETAs based on 15-minute slots are always wrong |
| **On-time score** on every doctor | No marketplace shows punctuality |
| **"Why this doctor" ranking, no paid ranking** | Paid placement is Practo's biggest trust complaint |
| **Reviews only from completed visits** | Fake or soft reviews |
| **Family profiles** (book for kids and parents) | Common ask, often clunky |
| **Doctor sees visit history** with that patient | Instant consults lose continuity |

| **Waiting-room TV + QR check-in** (B1) | `/tv/<practice>` screen, `/checkin/<practice>` page, printable `/poster/<practice>` |
| **Doctor delay broadcast** (B2) | "Running late" / "Close today" on the doctor's queue; ETAs shift and patients get an update |
| **Waitlist + freed-slot alerts** (B3) | "Want an earlier time?" on the booking ticket; cancellations ping the waitlist |
| **Doctor's own link, 0% commission** (B8) | `/dr/<name>`, QR, WhatsApp share, commission-saved stats, patient CSV export (Doctor → Clinic tools) |

Updates go to an in-app inbox (bell icon) today. The same calls are where WhatsApp / SMS plug in.

## B. Next to build (high impact, missing in the market)

Items 1, 2, 3 and 8 below are built (see the table above).

### 1. Waiting-room TV + QR check-in (1 week)
- A public "Now serving" screen URL for the clinic TV, reusing the flip-board we already have.
- A QR code at the clinic door: the patient scans it, gets checked in and sees their ticket. Walk-ins scan and join the line without the desk.
- **Why it wins:** it makes the queue visible in the room, cuts reception work, and every walk-in becomes an app user.

### 2. Doctor delay broadcast (3–4 days)
- Doctor taps "Running 30 min late" or "Emergency, clinic closed today".
- Every patient in the line gets a WhatsApp or SMS with the new ETA, and a one-tap reschedule when the clinic is closed.
- **Why it wins:** this is the most common clinic frustration, and nobody solves it today.

### 3. Waitlist and "earlier slot" alerts (1 week)
- "Notify me if anything opens earlier today."
- When someone cancels, the slot is offered to the waitlist first, and whoever accepts first gets it.
- **Why it wins:** fuller clinics for doctors, faster visits for patients. Practo just lets the slot go empty.

### 4. WhatsApp-first experience (2–3 weeks)
- Confirmations, reminders, queue pings ("You're 3rd. Leave now.") and prescriptions sent on WhatsApp.
- Booking by chat: "dentist near Indiranagar tomorrow evening" gives three slots as buttons.
- **Why it wins:** most Indian patients live in WhatsApp, and many never install another health app.

### 5. No-show protection (1 week, needs payments)
- An optional refundable booking deposit (e.g. ₹50, adjusted in the fee) that the doctor sets per practice.
- Reminders at T-24h and T-2h with a "confirm or release" button.
- A no-show history signal, shown only to the doctor.
- **Why it wins:** free bookings let patients book 3 doctors and show up at 1, which is a top doctor complaint.

### 6. Hybrid care: online ↔ in-clinic (2 weeks, needs video)
- From a video consult, the doctor taps "needs in-person exam" and offers their own clinic slots. The video fee counts toward the visit.
- After a clinic visit, the follow-up is offered on video with the same doctor.
- One care timeline per patient–doctor pair.
- **Why it wins:** Practo's online and offline worlds are separate, and instant consults go to random doctors.

### 7. Pre-visit intake (1 week)
- After booking, the patient fills symptoms, duration and current medicines, and uploads photos or old reports.
- The doctor sees a one-screen summary before calling them in.
- **Why it wins:** saves 3–5 minutes per consult, which also makes the ETA more accurate.

### 8. Doctor's own booking link, zero commission (3–4 days)
- Each doctor gets `nuvalyf.in/dr/kavya-rao` and a QR code for their clinic and Instagram.
- Patients who come through the doctor's own link are the doctor's: no commission, never shown competing doctors.
- The doctor can export their patient list at any time.
- **Why it wins:** doctors feel Practo "steals" their patients. This flips that.

## C. Later (deepens the moat)

| Feature | What it is |
|---|---|
| **Chronic care plans** | Diabetes, BP, thyroid, pregnancy: vitals log, auto follow-ups, med reminders, doctor dashboard of who's off-track |
| **Medicine reminders from the prescription** | Rx turns into reminders automatically; one tap to order medicines or book tests |
| **ABHA / ABDM health records** | Link the national health ID; consent-based sharing of reports between hospitals and our doctors |
| **Vernacular + voice** | Hindi, Kannada, Tamil, Telugu UI; voice search; prescription instructions translated for the patient |
| **Transparent pricing** | Doctors publish procedure prices (RCT, PRP, scans); patients see total cost before booking |
| **Caregiver mode** | Adult children manage elderly parents' visits, meds and reports from their own phone |
| **Smart overbooking** | Use no-show probability per slot to safely double-book, like airlines |
| **Doctor analytics** | Peak hours, no-show rate, average wait, revenue by practice |
| **Second opinions** | Upload reports and get a written opinion from a top specialist within 48h |
| **Home visits** | Doctor or nurse at home as a third consult mode |
| **Corporate & insurance OPD** | Company-paid consults and cashless insurance claims |

## D. Suggested order

1. QR check-in + waiting-room TV
2. Doctor delay broadcast
3. Waitlist / earlier-slot alerts
4. Doctor's own booking link (0% commission)
5. OTP login + Razorpay payments, which unlock deposits
6. WhatsApp notifications
7. Video consults + hybrid care
8. Pre-visit intake

Steps 1–4 need no outside service (no payment gateway, no WhatsApp approval, no video vendor), so they can ship first, while the business accounts for Razorpay, WhatsApp Business and the video vendor are being set up.
