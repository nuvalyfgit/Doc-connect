"""Demo data for local development.

    python -m app.seed          # wipes and recreates the dev database

Demo accounts (local dev only, all share the password DEMO_PASSWORD below):
    patient@docconnect.dev   patient portal
    doctor@docconnect.dev    doctor portal (Dr. Kavya Rao, live queue today)
    clinic@docconnect.dev    admin portal, clinic admin for one clinic
    admin@docconnect.dev     admin portal, platform super admin
"""

import asyncio
import itertools
import os
import random
from datetime import time, timedelta

from app.db import Base, SessionLocal, engine
from app.models import (
    Appointment,
    AppointmentSource,
    AppointmentStatus,
    BookingChannel,
    Clinic,
    ConsultMode,
    Doctor,
    PatientProfile,
    Practice,
    Prescription,
    QueueSession,
    Review,
    Role,
    ScheduleRule,
    Specialty,
    User,
    VerificationStatus,
)
from app.routers.patient import _CODE_CHARS
from app.security import hash_password
from app.services.booking import commission_for, slugify
from app.services.clock import now_local
from app.services.slots import day_slots

# The seeder writes ~2,500 appointments in one go. new_code() is random, which gives a
# ~0.3% chance of a duplicate across that many rows -- enough to fail a test run every
# few hundred times for no reason anyone could reproduce. Sequential here, random in
# production where the unique constraint plus a retry handles collisions.
_code_seq = itertools.count(1)


def new_code() -> str:
    n = next(_code_seq)
    body = ""
    for _ in range(6):
        n, rem = divmod(n, len(_CODE_CHARS))
        body = _CODE_CHARS[rem] + body
    return "DC-" + body


# Local default only. Deployed demos set DEMO_PASSWORD as a secret env var,
# because this repo is public.
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD") or "Demo@1234"

SPECIALTIES = [
    (
        "General Physician",
        "general-physician",
        "Fever, cold, everyday health",
        "fever,cold,cough,flu,body pain,weakness,infection",
    ),
    (
        "Dermatologist",
        "dermatologist",
        "Skin, hair and nails",
        "skin,acne,pimple,rash,hair fall,hair,dandruff,itching,eczema",
    ),
    ("Dentist", "dentist", "Teeth, gums and smiles", "tooth,teeth,tooth pain,gum,cavity,root canal,braces"),
    ("Pediatrician", "pediatrician", "Babies, kids and teens", "child,baby,kids,vaccination,infant"),
    ("Gynecologist", "gynecologist", "Women's health and pregnancy", "pregnancy,periods,pcos,pcod,women"),
    (
        "Orthopedist",
        "orthopedist",
        "Bones, joints and spine",
        "back pain,knee,joint,bone,fracture,spine,shoulder",
    ),
    (
        "Cardiologist",
        "cardiologist",
        "Heart and blood pressure",
        "heart,chest pain,bp,blood pressure,palpitation",
    ),
    ("ENT Specialist", "ent", "Ear, nose and throat", "ear,nose,throat,sinus,tonsils,hearing"),
    (
        "Psychiatrist",
        "psychiatrist",
        "Mind, mood and sleep",
        "anxiety,depression,stress,sleep,insomnia,mental health",
    ),
    (
        "Endocrinologist",
        "endocrinologist",
        "Diabetes, thyroid, hormones",
        "diabetes,sugar,thyroid,hormone,obesity",
    ),
]

# A few rows standing in for the OGD National Hospital Directory (import the full list with scripts/import_ogd.py).
OGD_SAMPLE = [
    ("Rajiv Gandhi Government General Hospital", "Tamil Nadu", "Chennai", "600003", "Park Town, Chennai"),
    (
        "Government Stanley Medical College Hospital",
        "Tamil Nadu",
        "Chennai",
        "600001",
        "Old Jail Road, Royapuram",
    ),
    (
        "Government Kilpauk Medical College Hospital",
        "Tamil Nadu",
        "Chennai",
        "600010",
        "Poonamallee High Road, Kilpauk",
    ),
    ("Victoria Hospital", "Karnataka", "Bengaluru Urban", "560002", "Fort Road, Kalasipalya"),
    ("Bowring and Lady Curzon Hospital", "Karnataka", "Bengaluru Urban", "560001", "Shivajinagar"),
    ("KC General Hospital", "Karnataka", "Bengaluru Urban", "560003", "Malleswaram"),
]

CLINICS = [
    ("Greenleaf Skin & Care", "12, 100 Feet Road", "Indiranagar", "Bengaluru", "080 4110 2201"),
    ("Smile Studio Dental", "88, 5th Block", "Koramangala", "Bengaluru", "080 4110 2202"),
    ("Arogya Family Clinic", "27th Main, Sector 2", "HSR Layout", "Bengaluru", "080 4110 2203"),
    ("Little Steps Children's Clinic", "9th Block East", "Jayanagar", "Bengaluru", "080 4110 2204"),
    ("Spine & Joint Centre", "ITPL Main Road", "Whitefield", "Bengaluru", "080 4110 2205"),
    ("Heartline Cardiac Clinic", "Road No. 12", "Banjara Hills", "Hyderabad", "040 4110 2206"),
    ("Mindspace Wellness", "Ayyappa Society", "Madhapur", "Hyderabad", "040 4110 2207"),
]

# name, gender, specialty slug, title, years, clinic idx (or None), fee, video fee (or None), langs, punctuality minutes
DOCTORS = [
    (
        "Kavya Rao",
        "female",
        "dermatologist",
        "MBBS, MD (Dermatology)",
        11,
        0,
        700,
        500,
        ["English", "Kannada", "Hindi"],
        4,
    ),
    (
        "Arjun Menon",
        "male",
        "dentist",
        "BDS, MDS (Endodontics)",
        9,
        1,
        500,
        None,
        ["English", "Malayalam"],
        6,
    ),
    (
        "Farah Siddiqui",
        "female",
        "general-physician",
        "MBBS, MD (Internal Medicine)",
        14,
        2,
        600,
        400,
        ["English", "Hindi", "Urdu"],
        3,
    ),
    (
        "Rohan Kulkarni",
        "male",
        "pediatrician",
        "MBBS, DCH, MD (Pediatrics)",
        8,
        3,
        800,
        600,
        ["English", "Marathi", "Kannada"],
        12,
    ),
    ("Meera Iyer", "female", "gynecologist", "MBBS, MS (OBG)", 17, 2, 900, 700, ["English", "Tamil"], 20),
    (
        "Vikram Shetty",
        "male",
        "orthopedist",
        "MBBS, MS (Ortho)",
        15,
        4,
        1000,
        None,
        ["English", "Kannada", "Tulu"],
        25,
    ),
    (
        "Sanjana Reddy",
        "female",
        "cardiologist",
        "MBBS, MD, DM (Cardiology)",
        19,
        5,
        1200,
        900,
        ["English", "Telugu", "Hindi"],
        8,
    ),
    (
        "Imran Khan",
        "male",
        "psychiatrist",
        "MBBS, MD (Psychiatry)",
        10,
        6,
        1000,
        900,
        ["English", "Hindi", "Urdu"],
        2,
    ),
    (
        "Neha Agarwal",
        "female",
        "endocrinologist",
        "MBBS, MD, DM (Endocrinology)",
        12,
        None,
        None,
        800,
        ["English", "Hindi"],
        5,
    ),
    (
        "Karthik Subramanian",
        "male",
        "ent",
        "MBBS, MS (ENT)",
        7,
        2,
        650,
        450,
        ["English", "Tamil", "Kannada"],
        10,
    ),
    (
        "Ananya Bose",
        "female",
        "dermatologist",
        "MBBS, DDVL",
        6,
        4,
        600,
        450,
        ["English", "Bengali", "Hindi"],
        15,
    ),
    ("Rahul Verma", "male", "general-physician", "MBBS", 4, None, None, 300, ["English", "Hindi"], 3),
]
PENDING = [
    ("Pooja Nair", "female", "pediatrician", "MBBS, MD (Pediatrics)", 5, "KMC 104422"),
    ("Siddharth Jain", "male", "dentist", "BDS", 3, "KSDC 22871"),
]

PATIENT_NAMES = [
    "Aarav Mehta",
    "Diya Sharma",
    "Kabir Singh",
    "Ishita Patel",
    "Vihaan Gupta",
    "Saanvi Nair",
    "Aditya Rao",
    "Myra Kapoor",
    "Reyansh Joshi",
    "Anika Das",
    "Arnav Pillai",
    "Kiara Bhat",
    "Dhruv Malhotra",
    "Tara Krishnan",
    "Yash Chawla",
    "Zara Hussain",
    "Laksh Hegde",
    "Nisha Varma",
]

COMMENTS = [
    "Started on time, explained everything clearly.",
    "Very patient and didn't rush me. The live queue meant I barely waited.",
    "Good diagnosis, medicines worked within three days.",
    "Clinic was clean and the doctor listened properly.",
    "Bit of a wait but the consult was worth it.",
    "Video call quality was great, felt like an in-person visit.",
    "Clear prescription and a follow-up plan. Recommended.",
    "Friendly with my kid, which made a huge difference.",
]

RX = {
    "dermatologist": (
        "Acne vulgaris (moderate)",
        [
            ("Adapalene 0.1% gel", "Pea-sized", "Night", "8 weeks"),
            ("Clindamycin 1% gel", "Thin layer", "Morning", "6 weeks"),
        ],
        "Use a gentle cleanser twice a day. Sunscreen SPF 50 every morning.",
    ),
    "general-physician": (
        "Viral fever",
        [
            ("Paracetamol 650 mg", "1 tab", "SOS, max 3/day", "3 days"),
            ("ORS sachet", "1 in 1L water", "Through the day", "3 days"),
        ],
        "Rest, fluids, and come back if fever lasts beyond 3 days.",
    ),
    "dentist": (
        "Dental caries, lower left molar",
        [("Ibuprofen 400 mg", "1 tab", "After food, twice", "3 days")],
        "Soft diet for 24 hours. Root canal session booked.",
    ),
}


def _rules_for(practice: Practice, demo: bool, video: bool) -> list[ScheduleRule]:
    if demo:
        # The demo doctor works every day so the live queue is always alive.
        spans = (
            [(time(8, 0), time(14, 0)), (time(15, 0), time(22, 0))]
            if not video
            else [(time(20, 0), time(22, 0))]
        )
        days = range(7)
    elif video:
        spans, days = [(time(20, 0), time(22, 0))], range(6)
    else:
        spans, days = [(time(10, 0), time(13, 30)), (time(17, 0), time(20, 30))], range(6)
    return [
        ScheduleRule(practice_id=practice.id, weekday=d, start_time=s, end_time=e)
        for d in days
        for s, e in spans
    ]


class SeedRefused(RuntimeError):
    """Raised instead of wiping a database that may hold real data."""


def _guard() -> None:
    """The seeder drops every table. Refuse anywhere that isn't throwaway (task P0-03).

    There is deliberately no override flag: if you genuinely mean to wipe the database,
    change ENVIRONMENT first, which is a decision you have to make on purpose.
    """
    from app.config import SEEDABLE_ENVIRONMENTS, get_settings

    settings = get_settings()
    if not settings.seeding_allowed:
        raise SeedRefused(
            f"Refusing to seed: ENVIRONMENT={settings.environment!r} may hold real data, "
            f"and seeding drops every table. Allowed only in: "
            f"{', '.join(sorted(SEEDABLE_ENVIRONMENTS))}. "
            "To create an administrator on a real database, use: python -m app.create_admin"
        )


def _head_revision() -> str | None:
    """The newest Alembic revision, read from the scripts without touching the DB."""
    from pathlib import Path

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    # backend/db/alembic.ini. `script_location` in there is %(here)s-relative, so
    # ScriptDirectory resolves the revisions no matter what the working directory is.
    ini = Path(__file__).resolve().parent.parent / "db" / "alembic.ini"
    if not ini.exists():
        return None
    return ScriptDirectory.from_config(Config(str(ini))).get_current_head()


async def _stamp_alembic_head(conn, head: str | None) -> None:
    """Record the schema as being at head after a rebuild.

    seed() recreates the schema from the models, and `alembic check` enforces that the
    models and head agree — so the rebuilt schema *is* head. Without this row, the next
    `alembic upgrade head` would believe the database were empty and try to create
    tables that already exist.
    """
    from sqlalchemy import text

    if not head:
        return
    await conn.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)"))
    await conn.execute(text("DELETE FROM alembic_version"))
    await conn.execute(text("INSERT INTO alembic_version (version_num) VALUES (:v)"), {"v": head})


async def seed() -> None:
    _guard()
    # Resolved BEFORE anything is dropped. A missing or broken Alembic install should
    # stop the seed while the database is still intact, not after drop_all() has run.
    head = _head_revision()
    rnd = random.Random(7)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        await _stamp_alembic_head(conn, head)

    pw = hash_password(DEMO_PASSWORD)
    now = now_local()
    today = now.date()

    async with SessionLocal() as db:
        specs = {}
        for name, slug, blurb, kw in SPECIALTIES:
            s = Specialty(name=name, slug=slug, blurb=blurb, keywords=kw)
            db.add(s)
            specs[slug] = s
        clinics = []
        for name, addr, loc, city, phone in CLINICS:
            c = Clinic(name=name, address=addr, locality=loc, city=city, phone=phone)
            db.add(c)
            clinics.append(c)
        await db.flush()

        db.add(
            User(
                email="admin@docconnect.dev",
                full_name="Platform Admin",
                password_hash=pw,
                role=Role.super_admin,
            )
        )
        # A second platform admin: appeals must be decided by someone other than the admin who rejected.
        db.add(
            User(
                email="admin2@docconnect.dev",
                full_name="Second Admin",
                password_hash=pw,
                role=Role.super_admin,
            )
        )
        from app.models import OgdHospital

        for name, state, district, pin, addr in OGD_SAMPLE:
            db.add(OgdHospital(name=name, state=state, district=district, pincode=pin, address=addr))
        db.add(
            User(
                email="clinic@docconnect.dev",
                full_name="Ritu Desai",
                password_hash=pw,
                role=Role.clinic_admin,
                clinic_id=clinics[0].id,
            )
        )

        # Patients
        patients: list[PatientProfile] = []
        demo_patient_user = None
        for i, name in enumerate(PATIENT_NAMES):
            email = "patient@docconnect.dev" if i == 0 else f"{name.split()[0].lower()}{i}@example.com"
            u = User(
                email=email,
                full_name=name,
                phone=f"98450{10000 + i * 37:05d}",
                password_hash=pw,
                role=Role.patient,
            )
            db.add(u)
            await db.flush()
            p = PatientProfile(
                user_id=u.id, name=name, relation="self", gender=rnd.choice(["male", "female"])
            )
            db.add(p)
            patients.append(p)
            if i == 0:
                demo_patient_user = u
                db.add(PatientProfile(user_id=u.id, name="Riya Mehta", relation="child", gender="female"))
                demo_parent = PatientProfile(
                    user_id=u.id, name="Sunil Mehta", relation="parent", gender="male"
                )
                db.add(demo_parent)
        await db.flush()

        # Doctors + practices + schedules
        doctors = []
        for idx, (name, gender, slug, title, yrs, clinic_i, fee, vfee, langs, late) in enumerate(DOCTORS):
            email = "doctor@docconnect.dev" if idx == 0 else f"dr.{name.split()[0].lower()}@docconnect.dev"
            u = User(
                email=email,
                full_name=f"Dr. {name}",
                phone=f"99000{20000 + idx * 41:05d}",
                password_hash=pw,
                role=Role.doctor,
            )
            db.add(u)
            await db.flush()
            d = Doctor(
                user_id=u.id,
                slug=slugify(name),
                specialty_id=specs[slug].id,
                title=title,
                experience_years=yrs,
                gender=gender,
                registration_no=f"KMC {80000 + idx * 731}",
                council="Karnataka Medical Council",
                languages=langs,
                verification_status=VerificationStatus.verified,
                verified_at=now - timedelta(days=60),
                profile_status="verified",
                registry_result="found",
                registry_checked_at=now - timedelta(days=60),
                system_of_medicine="dentistry" if slug == "dentist" else "allopathy",
                bio=f"{title}. {yrs} years of practice. Believes a good consult starts on time and ends with a clear plan.",
            )
            db.add(d)
            await db.flush()
            practices = []
            if clinic_i is not None:
                p = Practice(
                    doctor_id=d.id,
                    clinic_id=clinics[clinic_i].id,
                    mode=ConsultMode.in_clinic,
                    fee=fee,
                    slot_minutes=15,
                )
                db.add(p)
                await db.flush()
                db.add_all(_rules_for(p, idx == 0, False))
                practices.append(p)
            if vfee is not None:
                p = Practice(doctor_id=d.id, mode=ConsultMode.video, fee=vfee, slot_minutes=15)
                db.add(p)
                await db.flush()
                db.add_all(_rules_for(p, idx == 0, True))
                practices.append(p)
            doctors.append((d, practices, late, slug))

        for name, gender, slug, title, yrs, reg in PENDING:
            u = User(
                email=f"dr.{name.split()[0].lower()}@docconnect.dev",
                full_name=f"Dr. {name}",
                password_hash=pw,
                role=Role.doctor,
            )
            db.add(u)
            await db.flush()
            db.add(
                Doctor(
                    user_id=u.id,
                    slug=slugify(name),
                    specialty_id=specs[slug].id,
                    title=title,
                    experience_years=yrs,
                    gender=gender,
                    registration_no=reg,
                    council="Karnataka Medical Council",
                    languages=["English"],
                    system_of_medicine="dentistry" if slug == "dentist" else "allopathy",
                    profile_status="in_review",
                    verification_status=VerificationStatus.pending,
                    submitted_at=now - timedelta(hours=5),
                )
            )
        await db.flush()

        # Past visits (last 21 days) give ratings, on-time scores and charts real data.
        for d, practices, late, slug in doctors:
            for p in practices:
                rules = list(_rules_for(p, d is doctors[0][0], p.mode == ConsultMode.video))
                for back in range(21, 0, -1):
                    day = today - timedelta(days=back)
                    for token, (s, e) in enumerate(day_slots(p, rules, day), start=1):
                        if rnd.random() > 0.35:
                            continue
                        pat = rnd.choice(patients)
                        roll = rnd.random()
                        status = (
                            AppointmentStatus.completed
                            if roll < 0.86
                            else (AppointmentStatus.no_show if roll < 0.93 else AppointmentStatus.cancelled)
                        )
                        started = s + timedelta(minutes=max(0, rnd.gauss(late, 4)))
                        done = started + timedelta(minutes=max(4, rnd.gauss(12, 3)))
                        channel = (
                            BookingChannel.doctor_link if rnd.random() < 0.3 else BookingChannel.marketplace
                        )
                        a = Appointment(
                            code=new_code(),
                            practice_id=p.id,
                            doctor_id=d.id,
                            patient_profile_id=pat.id,
                            channel=channel,
                            commission=await commission_for(db, p.fee, channel),
                            booked_by_user_id=pat.user_id,
                            mode=p.mode,
                            status=status,
                            visit_date=day,
                            start_at=s,
                            end_at=e,
                            token_no=token,
                            fee=p.fee,
                            checked_in_at=s - timedelta(minutes=5)
                            if status == AppointmentStatus.completed
                            else None,
                            started_at=started if status == AppointmentStatus.completed else None,
                            completed_at=done if status == AppointmentStatus.completed else None,
                            # Task P2-04: the on-time percentage reads this column, so
                            # demo data has to carry it or every doctor looks untimed.
                            # Derived from the realised `started`, not from `late` --
                            # `late` is only the mean the gaussian above was drawn from.
                            minutes_late=int((started - s).total_seconds() // 60)
                            if status == AppointmentStatus.completed
                            else None,
                            cancelled_at=s - timedelta(hours=3)
                            if status == AppointmentStatus.cancelled
                            else None,
                        )
                        db.add(a)
                        # Linked through relationships (not ids) so everything
                        # inserts in a few batched round trips, not thousands.
                        if status == AppointmentStatus.completed:
                            if rnd.random() < 0.45:
                                rating = 5 if late < 10 and rnd.random() < 0.7 else rnd.choice([3, 4, 4, 5])
                                db.add(
                                    Review(
                                        appointment=a,
                                        doctor_id=d.id,
                                        rating=rating,
                                        comment=rnd.choice(COMMENTS),
                                        created_at=done + timedelta(hours=3),
                                    )
                                )
                            if slug in RX and rnd.random() < 0.5:
                                diag, meds, adv = RX[slug]
                                db.add(
                                    Prescription(
                                        appointment=a,
                                        diagnosis=diag,
                                        advice=adv,
                                        medicines=[
                                            {
                                                "name": n,
                                                "dosage": ds,
                                                "frequency": f,
                                                "duration": du,
                                                "notes": "",
                                            }
                                            for n, ds, f, du in meds
                                        ],
                                    )
                                )
        await db.flush()

        # Today: the demo doctor's clinic queue is live right now.
        demo_doc, demo_practices, _, _ = doctors[0]
        clinic_p = demo_practices[0]
        rules = _rules_for(clinic_p, True, False)
        slots = day_slots(clinic_p, rules, today)
        past = [(i, s, e) for i, (s, e) in enumerate(slots, start=1) if e <= now]
        future = [(i, s, e) for i, (s, e) in enumerate(slots, start=1) if s > now + timedelta(minutes=10)]
        db.add(
            QueueSession(
                practice_id=clinic_p.id,
                visit_date=today,
                started_at=(slots[0][0] if slots else now) + timedelta(minutes=6),
            )
        )
        others = patients[1:]
        for i, s, e in past[-5:]:
            started = s + timedelta(minutes=rnd.randint(2, 9))
            db.add(
                Appointment(
                    code=new_code(),
                    practice_id=clinic_p.id,
                    doctor_id=demo_doc.id,
                    patient_profile_id=rnd.choice(others).id,
                    mode=clinic_p.mode,
                    status=AppointmentStatus.completed,
                    visit_date=today,
                    start_at=s,
                    end_at=e,
                    token_no=i,
                    fee=clinic_p.fee,
                    checked_in_at=s - timedelta(minutes=4),
                    started_at=started,
                    completed_at=started + timedelta(minutes=rnd.randint(8, 14)),
                    minutes_late=int((started - s).total_seconds() // 60),  # task P2-04
                )
            )
        current = next(((i, s, e) for i, (s, e) in enumerate(slots, start=1) if s <= now < e), None)
        if current:
            i, s, e = current
            db.add(
                Appointment(
                    code=new_code(),
                    practice_id=clinic_p.id,
                    doctor_id=demo_doc.id,
                    patient_profile_id=others[3].id,
                    mode=clinic_p.mode,
                    status=AppointmentStatus.in_consult,
                    visit_date=today,
                    start_at=s,
                    end_at=e,
                    token_no=i,
                    fee=clinic_p.fee,
                    reason="Rash on forearm",
                    checked_in_at=s - timedelta(minutes=3),
                    started_at=max(s, now - timedelta(minutes=4)),
                )
            )
        reasons = [
            "Hair fall for two months",
            "Acne follow-up",
            "Itchy scalp",
            "Mole check",
            "Pigmentation",
            "Eczema flare-up",
        ]
        for n, (i, s, e) in enumerate(future[:6]):
            pat = patients[0] if n == 2 else others[5 + n]
            db.add(
                Appointment(
                    code=new_code(),
                    practice_id=clinic_p.id,
                    doctor_id=demo_doc.id,
                    patient_profile_id=pat.id,
                    booked_by_user_id=pat.user_id,
                    mode=clinic_p.mode,
                    status=AppointmentStatus.checked_in if n == 0 else AppointmentStatus.confirmed,
                    visit_date=today,
                    start_at=s,
                    end_at=e,
                    token_no=i,
                    fee=clinic_p.fee,
                    reason=reasons[n],
                    checked_in_at=now - timedelta(minutes=2) if n == 0 else None,
                )
            )
        walk = PatientProfile(name="Gopal Krishna", phone="9845012345", relation="self")
        db.add(walk)
        await db.flush()
        db.add(
            Appointment(
                code=new_code(),
                practice_id=clinic_p.id,
                doctor_id=demo_doc.id,
                patient_profile_id=walk.id,
                mode=clinic_p.mode,
                source=AppointmentSource.walk_in,
                channel=BookingChannel.clinic,
                status=AppointmentStatus.checked_in,
                visit_date=today,
                token_no=101,
                fee=clinic_p.fee,
                reason="Walk-in: skin allergy",
                checked_in_at=now - timedelta(minutes=7),
            )
        )

        # Demo patient: an upcoming video consult and a past visit with a prescription.
        sanjana, s_practices, _, _ = doctors[6]
        video = next(p for p in s_practices if p.mode == ConsultMode.video)
        d2 = today + timedelta(days=2)
        while d2.weekday() == 6:
            d2 += timedelta(days=1)
        vs, ve = day_slots(video, _rules_for(video, False, True), d2)[2]
        db.add(
            Appointment(
                code=new_code(),
                practice_id=video.id,
                doctor_id=sanjana.id,
                patient_profile_id=demo_parent.id,
                booked_by_user_id=demo_patient_user.id,
                mode=ConsultMode.video,
                visit_date=d2,
                start_at=vs,
                end_at=ve,
                token_no=3,
                fee=video.fee,
                reason="BP readings high for a week (for Dad)",
            )
        )
        # Demo addresses (@docconnect.dev, @example.com) cannot receive mail, and every
        # patient and doctor must have a proved address to sign in. The seeder only runs
        # in throwaway environments, so it vouches for its own demo accounts; the
        # placeholder addresses of mobile-number accounts (.invalid) stay unproved.
        from sqlalchemy import update

        await db.execute(
            update(User)
            .where(User.email_verified_at.is_(None), ~User.email.endswith(".invalid"))
            .values(email_verified_at=now)
        )
        await db.commit()

    print("Seeded. Demo accounts are listed at the top of app/seed.py.")


async def is_empty() -> bool:
    """True when there's no data yet (or no tables). Used by the deploy start command."""
    from sqlalchemy import func, select

    from app.db import create_all

    await create_all()
    async with SessionLocal() as db:
        return not await db.scalar(select(func.count(User.id)))


async def main(argv: list[str]) -> None:
    # DEMO_RESET_ON_START was removed in task P0-02. It overrode the --if-empty guard,
    # so one forgotten "true" re-wiped the database on every restart -- and on a free
    # tier that sleeps, "every restart" means several times a day.
    _guard()
    if "--if-empty" in argv and not await is_empty():
        print("Database already has data. Skipping seed.")
        return
    await seed()


if __name__ == "__main__":
    import sys

    try:
        asyncio.run(main(sys.argv[1:]))
    except SeedRefused as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from None
