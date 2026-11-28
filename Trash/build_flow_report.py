"""Builds docs/DocConnect_System_Flow_Current.pdf: how DocConnect works today.

    python -I docs/build_flow_report.py
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "DocConnect_System_Flow_Current.pdf"
LOGO = ROOT / "frontend" / "public" / "brand" / "nuvalyf-on-light.png"

BRAND = colors.HexColor("#0b7a78")
BRAND_DARK = colors.HexColor("#115e59")
SLATE = colors.HexColor("#22303a")
MINT = colors.HexColor("#f0fdfa")
MINT2 = colors.HexColor("#ccfbf1")
INK = colors.HexColor("#18181b")
INK2 = colors.HexColor("#52525b")
LINE = colors.HexColor("#d4e7e4")

for name, file in (("Body", "arial.ttf"), ("Bold", "arialbd.ttf")):
    pdfmetrics.registerFont(TTFont(name, f"C:/Windows/Fonts/{file}"))

S = {
    "title": ParagraphStyle("title", fontName="Bold", fontSize=24, leading=29, textColor=SLATE, spaceAfter=6),
    "sub": ParagraphStyle("sub", fontName="Body", fontSize=11, leading=15, textColor=INK2),
    "h1": ParagraphStyle("h1", fontName="Bold", fontSize=16, leading=20, textColor=BRAND_DARK, spaceBefore=14, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Bold", fontSize=12, leading=16, textColor=SLATE, spaceBefore=10, spaceAfter=3),
    "p": ParagraphStyle("p", fontName="Body", fontSize=9.5, leading=13.5, textColor=INK, spaceAfter=4, alignment=TA_LEFT),
    "b": ParagraphStyle("b", fontName="Body", fontSize=9.5, leading=13.5, textColor=INK, leftIndent=12, bulletIndent=3, spaceAfter=1.5),
    "cell": ParagraphStyle("cell", fontName="Body", fontSize=8.5, leading=11.5, textColor=INK),
    "cellh": ParagraphStyle("cellh", fontName="Bold", fontSize=8.5, leading=11.5, textColor=colors.white),
    "note": ParagraphStyle("note", fontName="Body", fontSize=9, leading=12.5, textColor=BRAND_DARK),
}

story = []


def h1(t): story.append(Paragraph(t, S["h1"]))
def h2(t): story.append(Paragraph(t, S["h2"]))
def p(t): story.append(Paragraph(t, S["p"]))
def bullets(items): story.extend(Paragraph(i, S["b"], bulletText="•") for i in items)


def note(t):
    tb = Table([[Paragraph(t, S["note"])]], colWidths=[174 * mm])
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), MINT), ("LINEBEFORE", (0, 0), (0, -1), 3, BRAND),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.extend([Spacer(1, 3), tb, Spacer(1, 5)])


def table(head, rows, widths):
    data = [[Paragraph(h, S["cellh"]) for h in head]] + [[Paragraph(str(c), S["cell"]) for c in r] for r in rows]
    tb = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    tb.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, MINT]), ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.extend([Spacer(1, 3), tb, Spacer(1, 6)])


def stage(title, ui, rules, api=None):
    block = [Paragraph(title, S["h2"])]
    if ui:
        block.append(Paragraph(f"<font name='Bold' color='#115e59'>Screen:</font> {ui}", S["p"]))
    block += [Paragraph(r, S["b"], bulletText="•") for r in rules]
    if api:
        block.append(Paragraph(f"<font name='Bold' color='#115e59'>API:</font> <font size=8.5>{api}</font>", S["p"]))
    story.append(KeepTogether(block))


# ---------------------------------------------------------------- cover

story += [Image(str(LOGO), width=58 * mm, height=58 * mm * 0.32, kind="proportional", hAlign="LEFT"), Spacer(1, 14),
          Paragraph("DOCCONNECT: SYSTEM FLOW (AS BUILT)", S["title"]),
          Paragraph("How the patient, doctor and admin flows work in the current build", S["sub"]), Spacer(1, 10)]
table(["", ""], [
    ["Prepared by", "NuvaLyf DocConnect engineering"],
    ["Date", "18 November 2026"],
    ["Based on", "Patient Module, Doctor Module, Video Consult and Doctor Verification flow documents by Priyanka G (R&amp;D)"],
    ["Build", "Local development build (not yet deployed)"],
], [40, 134])
p("<b>In scope:</b> patient mobile sign-in and family profiles, doctor discovery and booking, waitlist, live tokens and ETAs, "
  "QR check-in and walk-ins, the doctor's live queue (running late, call next, no-show and undo, close today), consultation "
  "notes and versioned prescriptions, video consults, reminders and in-app notifications, doctor sign-up with three-gate "
  "verification, the admin verification queue, the audit log, consent records and the EMR event outbox.")
note("Items marked <b>test mode</b> work end to end today but need a provider or credentials before going live: SMS/WhatsApp, "
     "100ms video, ABDM registries and the NuvaLyf EMR webhook. See section 9.")

# ---------------------------------------------------------------- 1. architecture

h1("1. System architecture")
table(["Component", "Technology", "Responsibility"], [
    ["Web app", "Next.js (App Router, TypeScript), Tailwind", "Patient site, doctor portal, admin portal, reception confirmation page. Talks to the API through a same-origin proxy."],
    ["API", "FastAPI, Pydantic v2, SQLAlchemy 2 (async)", "All business rules, authentication and validation. REST under /api."],
    ["Database", "PostgreSQL in shared environments (SQLite on a laptop)", "System of record. New columns are added on start-up until Alembic migrations exist."],
    ["Background jobs", "Async loops inside the API process", "Visit reminders and reception-link reminders every 5 min; EMR outbox delivery every 30 s."],
    ["Files", "Private folder on the server", "Verification documents. Opened only through signed links that expire after 15 minutes."],
    ["Integrations", "Adapters", "Video (100ms), medical registries (manual for now), EMR webhook, SMS/WhatsApp (to add)."],
], [28, 50, 96])
h2("Architecture rules")
bullets([
    "The API is the only place business rules live. The web app never writes to the database.",
    "Three separate portals (patient, doctor, admin), each with its own cookie, so one browser can be signed in to all three.",
    "Every outbound side effect for the EMR is written to an outbox table in the same transaction as the change.",
    "Clinical reads and every decision are written to an append-only audit log with the actor, time and IP.",
    "ETAs are computed from the live queue on every read, using the doctor's real median consult time.",
])

# ---------------------------------------------------------------- 2. patient

story.append(PageBreak())
h1("2. Patient flow")
stage("Stage 0. Sign in and family profiles", "/login (mobile code by default; email and password as a fallback)", [
    "Patient enters a 10-digit Indian mobile number and a 6-digit code. Codes last 5 minutes, allow 3 tries, can be resent after 30 seconds, at most 5 per hour per number. Only a hash of the code is stored.",
    "A new number is asked for a name once; the account and the 'self' profile are created, and care and notification consent are recorded.",
    "A number that belongs to a doctor or clinic account is refused (one role per account).",
    "One account covers the family: appointments attach to a profile, not the account.",
], "POST /auth/patient/otp/request, POST /auth/patient/otp/verify, GET and POST /patient/profiles")
stage("Stage 1. Find a doctor", "/doctors, home page chips", [
    "Search by name, specialty or symptom (for example 'tooth pain' finds a dentist). Filters: mode, available today, female doctor, fee limit. Sorts: best match, soonest, fee, experience.",
    "Only verified doctors with at least one bookable facility appear. Each card shows the 'Usually on time' badge from real punctuality.",
], "GET /doctors, GET /specialties")
stage("Stage 2. Doctor page and slots", "/doctors/[id] and the commission-free /dr/[slug]", [
    "Shows the profile, reviews and a 14-day slot strip. Booked, blocked and past slots are struck through.",
    "Days the doctor closed are not bookable.",
], "GET /doctors/{id}, GET /doctors/{id}/slots")
stage("Stage 3. Booking and token", "Booking panel on the doctor page", [
    "The slot must be on the doctor's schedule, in the future and free. A profile can't hold two bookings with the same doctor on one day.",
    "Returns a token number and a DC-XXXXXX booking code. Commission depends on the channel (marketplace, doctor link, clinic).",
    "The doctor's bell shows 'New booking'. An appointment.booked event goes to the EMR outbox.",
], "POST /patient/appointments")
stage("Stage 4. Waitlist", "'Want an earlier time?' on the doctor page", [
    "When a slot frees up, waiting patients are told in order. The first to book wins.",
], "GET, POST, DELETE /patient/waitlist")
stage("Stage 5. My visits and cancellation", "/appointments", [
    "Upcoming and past tabs, with a live banner for today's visit. Free cancellation until the slot starts; the doctor is told and the waitlist is offered the slot.",
    "Card at the bottom: 'Share my visits with my clinic's records' turns EMR sharing consent on or off.",
], "GET /patient/appointments, POST /patient/appointments/{id}/cancel, GET and PUT /patient/consents")
stage("Stage 6. Live ticket and ETA", "/appointments/[id] (refreshes every 15 seconds)", [
    "Shows now serving, people ahead and the expected time. 'Leave home at' uses the chosen travel time (10, 20, 30, 45 minutes).",
    "A running-late notice from the doctor appears at the top and is already included in the ETA.",
])
stage("Stage 7. Notification bell", "Bell in the header", [
    "In-app updates: booking confirmed, running late, doctor is back, clinic closed, slot opened, reminders, prescription ready, review request.",
    "Reminders: one within 24 hours of the visit and one about 2 hours before, each sent once. Last-minute bookings skip them.",
], "GET /patient/notifications, POST /patient/notifications/read")
stage("Stage 8. Check-in at the clinic", "/checkin/[practiceId] from the door poster QR, /tv/[practiceId] for the waiting room", [
    "'I'm here' marks a booked patient as arrived; the doctor's bell shows it. Without a booking, the patient can join the line as a walk-in (W1, W2...) once the session is live.",
], "POST /patient/appointments/{id}/check-in, POST /patient/walk-in")
stage("Stage 9. Consult (clinic or video)", None, [
    "Clinic: the doctor calls the token and the ticket shows 'It's your turn'.",
    "Video: see section 4.",
])
stage("Stage 10. Prescription and review", "Visit page", [
    "The patient sees a prescription only after the doctor shares it. If the doctor edits it later, the patient keeps the last shared version until a new one is shared (version 2, 3...).",
    "Print or save as PDF from the browser. After a completed visit the patient is asked for a 1 to 5 star review (one per visit).",
], "GET /patient/appointments/{id}, POST /patient/appointments/{id}/review")

# ---------------------------------------------------------------- 3. doctor

story.append(PageBreak())
h1("3. Doctor flow")
stage("Stage 0. Sign up and sign in", "/doctor/join and /doctor/login", [
    "Mobile number and 6-digit code (same rules as patients). New numbers create a doctor account and go to /doctor/onboarding. Older demo accounts can still use email and password.",
    "Until the doctor has the Verified badge, every doctor page redirects to the verification page.",
])
stage("Stage 1. Verification (three gates)", "/doctor/onboarding", [
    "Gate I profile, gate II facility, gate III facility confirms the doctor. Details in section 5.",
])
stage("Stage 2. Schedule and fee", "Per facility on the verification page, and later on Schedule", [
    "Fee, time per patient (5, 10, 15, 20 or 30 minutes) and weekly sessions in 24-hour time. Sessions on one day can't overlap.",
    "Leave and blocked time; existing bookings are never moved when the schedule changes.",
])
stage("Stage 3. Start session and live queue", "Live queue (refreshes every 10 seconds)", [
    "Start session opens the day's queue. The line is ordered by slot time, walk-ins by arrival.",
    "Mark arrived and no-show. No-show unlocks only 15 minutes after the patient's slot. Both marks can be undone for 5 minutes.",
    "Walk-ins can be added from the queue (W tokens).",
])
stage("Stage 4. Call next", None, [
    "'Done, call next' completes the patient in the room and calls the first patient who has arrived.",
    "If no one has arrived, the button says so and each patient has 'Call in' to call a chosen patient.",
    "Completing a visit sends the patient a review request and an appointment.completed EMR event.",
])
stage("Stage 5. Running late", None, [
    "10 to 60 minutes plus an optional note. Every waiting patient gets their new ETA.",
    "While the notice is on, calling patients is blocked. 'I'm back' clears it and tells everyone the queue is moving.",
])
stage("Stage 6. Notes and prescription", "/doctor/appointments/[id]", [
    "Diagnosis, medicines (dose, frequency, duration), tests, advice and follow-up. The draft saves automatically 10 seconds after typing stops and only the doctor sees it.",
    "'Save and share' freezes version 1 and notifies the patient. Later edits make a new draft; 'Share updated version' creates version 2.",
], "PUT /doctor/appointments/{id}/prescription, POST /doctor/appointments/{id}/prescription/share")
stage("Stage 7. Close today", "'Close today' on the queue", [
    "Only for a real closure: a reason is required and the doctor types CLOSE. Blocked while a patient is in consult.",
    "Everyone waiting is cancelled with a rebook link; the day can't be restarted. Only a platform admin can reopen it.",
], "POST /doctor/queue/announce, POST /admin/closures/{practice}/reopen")
stage("Stage 8. Doctor notifications", "Bell next to the logo", [
    "New booking, cancellation, patient arrived, patient in the video waiting room, verification decisions and reception confirmations.",
])

# ---------------------------------------------------------------- 4. video

h1("4. Video consult flow")
table(["Step", "What happens", "Rule"], [
    ["Consent", "Patient accepts the telemedicine notice once per consult", "Telemedicine Practice Guidelines 2020; recorded as consent"],
    ["Room opens", "Join button appears on the visit page", "From 10 minutes before the slot until 60 minutes after it ends"],
    ["Patient joins", "Enters the room; counts as check-in; doctor is told", "Rejoin any time after a dropped call"],
    ["Doctor joins", "'Join video' on the queue or consult page; starts the consult; patient is told", "Blocked while a running-late notice is on"],
    ["Doctor no-show", "If the doctor hasn't joined 20 minutes after the slot", "Patient can cancel and rebook"],
    ["Visit complete", "The room is disabled so the link stops working", "Calls are not recorded; rooms in the India region"],
], [26, 82, 66])
note("Provider: 100ms (ready-made call page in a frame). Without keys a test call screen stands in. Payment for video is not built yet.")

# ---------------------------------------------------------------- 5. verification

story.append(PageBreak())
h1("5. Doctor verification (three gates)")
p("A doctor is visible to patients with the Verified badge only when gate I is verified and at least one facility has passed gates II and III. "
  "Only those facilities can be booked.")
table(["Gate", "Question", "Evidence", "Checked by", "Passes when"], [
    ["I. Profile", "Is this a registered doctor?", "Registry ID and council; then DigiLocker certificate, or state certificate plus degree", "Admin", "Central register match, or a valid certificate"],
    ["II. Facility", "Is the facility real?", "ROHINI ID, OGD list pick, or an uploaded certificate or letterhead", "System and admin", "ROHINI found, OGD hospital picked, or certificate approved"],
    ["III. Workplace", "Does the doctor work there?", "Single-use link to the facility's reception", "Reception (or admin by phone)", "Reception taps Approve"],
], [22, 30, 54, 26, 42])
h2("Gate I: the profile form")
table(["Field", "Behaviour"], [
    ["System of medicine", "Allopathy, Dentistry or Homoeopathy"],
    ["Department", "Shown only for Allopathy"],
    ["Qualifications", "MBBS, BDS or BHMS filled in first, then other degrees"],
    ["Registration ID", "Labelled with the exact register: NMC Indian Medical Register, DCI or NCH"],
    ["Medical council", "List of state councils for the chosen system"],
    ["Government ID, photo", "Uploads (PDF, JPG, PNG up to 10 MB). Government ID is visible to admins only"],
    ["Phone", "Already verified by OTP at sign-up"],
], [40, 134])
h2("Gate I: admin review (each step only if the earlier one fails)")
table(["Step", "What happens", "Outcome"], [
    ["1. Central register", "Admin searches the register for the doctor's system (link on the card) and records the result", "Found: approve"],
    ["2. DigiLocker", "'Request documents' sends the standard message: registration still syncing, upload the DigiLocker-verified State Council certificate", "Admin checks the stamp or QR and approves"],
    ["3. Escape hatch", "Doctor ticks 'My State Council is not available on DigiLocker' and uploads the state certificate and degree", "Admin compares both and approves or rejects"],
], [30, 100, 44])
h2("Gate II: the facility")
bullets([
    "Doctor enters the facility name, full address, state (list), district and pincode. A reception or admin phone or email is mandatory and can't be the doctor's own number.",
    "<b>Private hospital:</b> ROHINI ID (admin looks it up) or the clinical establishment / nursing home certificate.",
    "<b>Government hospital:</b> picked from the OGD National Hospital Directory with fuzzy search (passes gate II). If not listed, the doctor uploads the letterhead for manual review.",
    "<b>Clinic:</b> establishment certificate or municipal trade/health licence is mandatory.",
])
h2("Gate III: reception confirmation")
bullets([
    "Sent automatically when a facility is added: 'Dr. [Name] (Reg. No. [Number]) has listed [Facility] as their workplace. Approve / Decline'.",
    "The page (/confirm/[token]) shows the doctor's name, registration number and photo. The link is single use, stored hashed, expires after 7 days, gets one reminder at 48 hours and can be sent at most 3 times.",
    "No contact or no answer: the admin confirms by phone with a number from ROHINI, OGD or the certificate, and the number is recorded in the audit log. Gate III is never skipped.",
])
h2("Statuses, appeals and re-checks")
bullets([
    "Each gate has its own status (in review, needs information, verified, rejected, suspended); the doctor sees every status and reason.",
    "A rejected doctor can fix and resubmit, or appeal once. The appeal must be decided by a different admin than the one who rejected.",
    "Changing the council or registration ID sends gate I back to review and hides the badge. A new facility runs gates II and III on its own.",
    "Verified doctors are flagged for a yearly central-register re-check. A lapsed registration means suspension: hidden from patients, upcoming bookings flagged for the admin team.",
])

# ---------------------------------------------------------------- 6. admin

h1("6. Admin flow")
table(["Area", "What the admin does"], [
    ["Verification queue", "Tabs: To review (with hours waiting against the 24-hour target), Needs documents, Appeals, Yearly re-check, Verified, Rejected, Suspended, Signing up. Search by name or registration number."],
    ["Gate I actions", "Approve (records what was checked), Request documents, Reject (reason required), Suspend, Start a new review, Re-checked."],
    ["Gate II and III actions", "Facility checked, Request document, Reject, Confirmed by phone."],
    ["Closed days", "'Closed today' card on the overview with Reopen. Cancelled bookings stay cancelled."],
    ["Audit log", "Every view of a visit, prescription change, decision, consent change and closure, with the person, time and IP. Also shows EMR delivery counts and failures."],
], [36, 138])

# ---------------------------------------------------------------- 7. states

story.append(PageBreak())
h1("7. Appointment state machine")
table(["From", "To", "Triggered by", "Rules"], [
    ["(none)", "confirmed", "Patient books", "Free slot on the schedule, verified doctor, bookable facility, day not closed"],
    ["(none)", "checked_in", "QR walk-in or doctor adds walk-in", "Queue must be live; token W1, W2..."],
    ["confirmed", "checked_in", "Patient 'I'm here', doctor marks arrived, or patient joins video", "Only on the visit day; doctor's mark can be undone for 5 minutes"],
    ["confirmed", "cancelled", "Patient", "Until the slot starts (video: also when the doctor never joined)"],
    ["confirmed / checked_in", "cancelled", "Doctor closes the day", "Reason required; everyone notified with a rebook link"],
    ["confirmed / checked_in", "no_show", "Doctor", "Session started and 15 minutes past the slot; undo for 5 minutes"],
    ["checked_in", "in_consult", "Doctor calls the token or joins video", "Blocked while a running-late notice is on or the day is closed"],
    ["in_consult", "completed", "Doctor (Done or Complete visit)", "Review request sent; EMR event; video room closed"],
], [30, 24, 50, 70])

# ---------------------------------------------------------------- 8. platform

h1("8. Reliability, privacy and EMR sync")
table(["Piece", "How it works"], [
    ["Outbox", "patient.created, appointment.booked / cancelled / completed / no_show and prescription.shared are saved in the same transaction as the change. A background job posts them to the EMR webhook, signed with HMAC-SHA256, with a unique idempotency key. Retries after 1 min, 5 min, 30 min, 2 h, 6 h, then marked failed."],
    ["EMR consent", "Nothing is sent for a patient who hasn't turned on EMR sharing. Without an EMR URL events are recorded as skipped."],
    ["Consent records", "Care and notifications (account creation), telemedicine (video), EMR sharing (patient toggle), doctor terms (submit). Revoking keeps the history."],
    ["Audit log", "Append-only; admins only."],
    ["Documents", "Private storage, file type and size checks, 15-minute signed links, government IDs visible to admins only."],
], [32, 142])

# ---------------------------------------------------------------- 9. go-live

h1("9. Before going live")
table(["Needed", "Why", "Setting"], [
    ["SMS / WhatsApp provider", "Send sign-in codes, reminders and reception links (test mode shows them on screen today)", "Turn off OTP_DEV_ECHO"],
    ["100ms account", "Real video calls", "HMS_ACCESS_KEY, HMS_SECRET, HMS_TEMPLATE_ID, HMS_SUBDOMAIN"],
    ["NuvaLyf EMR webhook", "Deliver patient and visit events", "EMR_WEBHOOK_URL, EMR_WEBHOOK_SECRET"],
    ["OGD hospital directory", "Full government hospital list (demo has 6)", "python -m scripts.import_ogd file.csv"],
    ["Malware scanning", "Scan uploaded documents", "To add"],
    ["Video payments", "Collect fees and refunds for video", "To design"],
    ["ABDM access (optional)", "Automate HPR / HFR lookups instead of manual admin checks", "REGISTRY_MODE"],
], [42, 86, 46])

# ---------------------------------------------------------------- 10. demo

h1("10. Trying it locally")
table(["Portal", "Address", "Demo login"], [
    ["Patient", "http://localhost:3000", "Any new mobile number (code shown on screen), or patient@docconnect.dev"],
    ["Doctor", "http://localhost:3000/doctor/login", "doctor@docconnect.dev, or a new number via /doctor/join"],
    ["Admin", "http://localhost:3000/admin/login", "admin@docconnect.dev and admin2@docconnect.dev (for appeals)"],
], [22, 58, 94])
p("The demo password is in backend/app/seed.py. Reload clean demo data with <font name='Bold'>python -m app.seed</font> in the backend folder.")


def frame(c, d):
    c.saveState()
    c.setFillColor(BRAND)
    c.rect(0, A4[1] - 6 * mm, A4[0], 6 * mm, stroke=0, fill=1)
    c.setFont("Body", 8)
    c.setFillColor(INK2)
    c.drawString(18 * mm, 10 * mm, "NuvaLyf DocConnect · System flow (as built) · Confidential")
    c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{d.page}")
    c.restoreState()


doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                        title="DocConnect System Flow (as built)", author="NuvaLyf DocConnect")
doc.build(story, onFirstPage=frame, onLaterPages=frame)
print(OUT)
