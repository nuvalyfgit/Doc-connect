"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, ArrowUpRight, Bell, Building2, Clock, MapPin, Search, ShieldCheck, Video } from "lucide-react";
import { Avatar, cx, FlapNumber } from "@/components/ui";

const QUICK = [
  { label: "Tooth pain", q: "tooth pain" },
  { label: "Acne & skin", q: "acne" },
  { label: "Fever", q: "fever" },
  { label: "Back pain", q: "back pain" },
  { label: "Child unwell", q: "child" },
  { label: "Anxiety", q: "anxiety" },
];

export function HeroSearch({ cities }: { cities: string[] }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [city, setCity] = useState(cities[0] ?? "");
  const go = (query = q) => router.push(`/doctors?q=${encodeURIComponent(query)}${city ? `&city=${encodeURIComponent(city)}` : ""}`);

  return (
    <div className="w-full max-w-2xl">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          go();
        }}
        className="flex flex-col gap-2 rounded-2xl border border-line bg-white p-2 shadow-[6px_6px_0_0_var(--color-ink)] sm:flex-row sm:items-center sm:rounded-full"
      >
        <label className="flex flex-1 items-center gap-3 px-4">
          <Search className="size-5 shrink-0 text-brand" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="What's bothering you? Or a doctor's name"
            className="h-12 w-full bg-transparent text-[15px] outline-none placeholder:text-ink-3"
            aria-label="Search symptoms, specialties or doctors"
          />
        </label>
        <label className="flex items-center gap-2 border-line px-4 sm:border-l">
          <MapPin className="size-4 text-ink-3" />
          <select value={city} onChange={(e) => setCity(e.target.value)} className="h-12 bg-transparent pr-2 text-sm font-semibold outline-none" aria-label="City">
            {cities.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <button className="btn btn-primary h-12 px-6 text-[15px]">
          Find a doctor <ArrowRight className="size-4" />
        </button>
      </form>
      <div className="mt-4 flex flex-wrap gap-2">
        {QUICK.map((c) => (
          <button
            key={c.q}
            onClick={() => go(c.q)}
            className="rounded-full border border-line bg-white px-3.5 py-1.5 text-sm font-medium text-ink-2 transition hover:-translate-y-0.5 hover:border-brand hover:text-brand"
          >
            {c.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/** The hero's moving part: a real-looking token ticket whose queue advances. */
export function LiveTicketDemo() {
  const [ahead, setAhead] = useState(3);
  useEffect(() => {
    const t = setInterval(() => setAhead((a) => (a === 0 ? 3 : a - 1)), 3200);
    return () => clearInterval(t);
  }, []);
  const eta = 11 + ahead * 9;
  const serving = 7 - ahead + 3;

  return (
    <div className="relative mx-auto w-full max-w-[380px]">
      <div className="absolute -left-10 top-10 z-20 hidden w-60 animate-rise rounded-2xl border border-line bg-white p-3.5 shadow-lift [animation-delay:600ms] lg:block">
        <div className="flex items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-mint-100 text-brand"><Bell className="size-4" /></span>
          <div className="text-[13px] leading-snug">
            <div className="font-bold">Dr. Rao is running 12 min late</div>
            <div className="text-ink-3">We moved your ETA. Leave home at 10:52.</div>
          </div>
        </div>
      </div>

      <div className="drop-shadow-[0_16px_28px_rgba(11,122,120,0.18)]">
      <div className="ticket [--cut:64%]">
        <div className="flex items-center justify-between px-6 pt-6">
          <span className="eyebrow text-ink-3">Token</span>
          <span className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-brand">
            <span className="relative flex size-2">
              <span className="absolute inset-0 animate-ping-slow rounded-full bg-brand" />
              <span className="relative size-2 rounded-full bg-brand" />
            </span>
            Live
          </span>
        </div>
        <div className="px-6">
          <div className="display text-4xl font-extrabold leading-[0.85] text-ink">10</div>
          <div className="mt-3 flex items-center gap-3">
            <Avatar name="Kavya Rao" size={40} />
            <div>
              <div className="font-bold">Dr. Kavya Rao</div>
              <div className="text-sm text-ink-3">Dermatologist · Indiranagar</div>
            </div>
          </div>
        </div>
        <div className="perf mx-6 mt-6" />
        <div className="grid grid-cols-3 gap-2 px-6 py-5">
          <div>
            <div className="eyebrow text-ink-3">Ahead</div>
            <div key={ahead} className="num mt-1 animate-rise text-2xl font-bold">{ahead}</div>
          </div>
          <div>
            <div className="eyebrow text-ink-3">Serving</div>
            <div key={serving} className="num mt-1 animate-rise text-2xl font-bold">{String(serving).padStart(2, "0")}</div>
          </div>
          <div>
            <div className="eyebrow text-ink-3">ETA</div>
            <div key={eta} className="num mt-1 animate-rise text-2xl font-bold text-brand">11:{String(eta).padStart(2, "0")}</div>
          </div>
        </div>
        <div className="flex gap-1.5 px-6 pb-6">
          {[0, 1, 2, 3, 4].map((i) => (
            <span
              key={i}
              className={cx(
                "h-2 flex-1 rounded-full transition-all duration-700",
                i < 3 - ahead + 1 ? "bg-brand" : i === 3 - ahead + 1 ? "bg-ink" : "bg-mint-100",
              )}
            />
          ))}
        </div>
      </div>
      </div>

      <div className="absolute -bottom-8 -right-6 z-20 hidden animate-rise items-center gap-3 rounded-2xl bg-ink px-4 py-3 text-white shadow-lift [animation-delay:900ms] sm:flex">
        <Video className="size-4 text-lime" />
        <div className="text-[13px] leading-tight">
          <div className="font-bold">Follow-up on video</div>
          <div className="text-white/60">Same doctor · Thu 8:15 PM</div>
        </div>
      </div>
    </div>
  );
}

export function SpecialtyMarquee({ items }: { items: { name: string; slug: string }[] }) {
  return (
    <div className="border-y border-line bg-white py-6">
      <div className="mx-auto flex max-w-6xl flex-wrap justify-center gap-2 px-4">
        {items.map((s) => (
          <Link key={s.slug} href={`/doctors?specialty=${s.slug}`} className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-semibold text-ink-2 transition hover:border-brand hover:text-brand">
            {s.name}
          </Link>
        ))}
      </div>
    </div>
  );
}

const MODES = {
  in_clinic: {
    icon: Building2,
    title: "In the clinic",
    steps: [
      ["Pick a slot", "Real slots from the doctor's own calendar. Walk-ins are in the same line."],
      ["Watch the line", "Your ETA updates as the doctor works. Leave home when we say."],
      ["Walk straight in", "Check in at the desk, get seen, prescription lands in your account."],
    ],
  },
  video: {
    icon: Video,
    title: "On video",
    steps: [
      ["Book the same doctor", "Not a random on-call doctor. The one you chose, at a fixed time."],
      ["Join from the browser", "No app needed. Share photos and reports during the call."],
      ["Switch to in-person", "Needs an exam? Your doctor moves you to their clinic in one tap."],
    ],
  },
} as const;

export function ModeSwitch() {
  const [mode, setMode] = useState<keyof typeof MODES>("in_clinic");
  const m = MODES[mode];
  return (
    <div className="grid items-start gap-10 lg:grid-cols-[1fr_1.3fr]">
      <div>
        <div className="eyebrow text-brand">Two ways in · one doctor</div>
        <h2 className="display mt-4 text-5xl font-bold sm:text-4xl">
          Online when it&apos;s quick.
          <br />
          <span className="text-brand">In person</span> when it matters.
        </h2>
        <p className="mt-5 max-w-md text-ink-2">
          Most apps treat video and clinic visits as two different worlds. Here it&apos;s one care history with one doctor,
          whichever way you walk in.
        </p>
        <div className="mt-8 inline-flex rounded-full border border-line p-1">
          {(Object.keys(MODES) as (keyof typeof MODES)[]).map((k) => {
            const Icon = MODES[k].icon;
            return (
              <button
                key={k}
                onClick={() => setMode(k)}
                className={cx("flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-bold transition-all", mode === k ? "bg-ink text-white" : "text-ink-2")}
              >
                <Icon className="size-4" /> {MODES[k].title}
              </button>
            );
          })}
        </div>
      </div>
      <ol key={mode} className="grid gap-4">
        {m.steps.map(([t, b], i) => (
          <li
            key={t}
            className="group flex animate-rise gap-5 rounded-xl border border-line bg-white p-6 transition hover:border-brand hover:shadow-[6px_6px_0_0_var(--color-brand)]"
            style={{ animationDelay: `${i * 90}ms` }}
          >
            <span className="display grid size-14 shrink-0 place-items-center rounded-2xl bg-mint-100 text-2xl font-extrabold text-brand transition group-hover:bg-brand group-hover:text-white">
              {i + 1}
            </span>
            <div>
              <div className="display text-2xl font-bold">{t}</div>
              <p className="mt-1 text-ink-2">{b}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function QueueBoardDemo() {
  const [n, setN] = useState(14);
  useEffect(() => {
    const t = setInterval(() => setN((x) => (x >= 19 ? 14 : x + 1)), 2800);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="rounded-2xl border border-white/10 bg-brand-900 p-6 sm:p-8">
      <div className="flex items-center justify-between">
        <span className="eyebrow text-white/50">Greenleaf Skin & Care · Room 2</span>
        <span className="eyebrow flex items-center gap-2 text-lime">
          <span className="size-1.5 animate-pulse rounded-full bg-lime" /> On air
        </span>
      </div>
      <div className="mt-6 eyebrow text-white/60">Now serving</div>
      <FlapNumber value={n} className="mt-3 text-5xl sm:text-5xl" />
      <div className="mt-8 grid grid-cols-3 gap-3">
        {[n + 1, n + 2, n + 3].map((t, i) => (
          <div key={t} className="rounded-2xl bg-white/[0.06] p-3.5">
            <div className="eyebrow text-white/40">Up next {i + 1}</div>
            <div className="num mt-1 text-2xl font-bold text-white">{String(t).padStart(2, "0")}</div>
            <div className="num text-xs text-white/50">~{(i + 1) * 11} min</div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function TrustCard() {
  return (
    <div className="relative">
      <div className="card relative z-10 p-6 shadow-lift">
        <div className="flex items-start gap-4">
          <Avatar name="Farah Siddiqui" size={56} />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5 font-bold">
              Dr. Farah Siddiqui <ShieldCheck className="size-4 text-brand" />
            </div>
            <div className="text-sm text-ink-3">General Physician · 14 yrs · HSR Layout</div>
            <div className="mt-4 flex flex-wrap gap-2">
              <span className="chip"><Clock className="size-3.5" /> Usually on time</span>
              <span className="chip">Available today</span>
              <span className="chip">Speaks Urdu</span>
            </div>
          </div>
        </div>
        <div className="mt-5 rounded-2xl bg-mint-50 p-4 text-sm">
          <div className="eyebrow mb-2 text-brand">Why you&apos;re seeing this doctor</div>
          <div className="space-y-1.5 text-ink-2">
            {[
              ["Matches “fever”", "+ relevance"],
              ["Started 94% of visits on time", "+ punctuality"],
              ["Free slot in 40 min", "+ availability"],
              ["Paid placement", "never"],
            ].map(([a, b]) => (
              <div key={a} className="flex justify-between gap-4">
                <span>{a}</span>
                <span className={cx("num font-semibold", b === "never" ? "text-danger" : "text-brand")}>{b}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="absolute -right-3 -top-3 z-0 h-full w-full rounded-[1.25rem] border border-line bg-mint-200" />
    </div>
  );
}

export function DoctorCta() {
  return (
    <div className="ticket overflow-hidden bg-white [--cut:50%] [--notch:22px]">
      <div className="grid gap-8 p-8 sm:p-12 lg:grid-cols-[1.4fr_1fr] lg:items-center">
        <div>
          <div className="eyebrow text-brand">For doctors & clinics</div>
          <h2 className="display mt-3 text-5xl font-bold sm:text-4xl">
            Run the whole queue from one screen.
          </h2>
          <p className="mt-4 max-w-lg text-ink-2">
            Online bookings, phone bookings and walk-ins in one line. Patients see their ETA, so your waiting room
            stops being a waiting room. Your patient list is yours, always exportable.
          </p>
        </div>
        <div className="flex flex-col gap-3 sm:flex-row lg:flex-col lg:items-stretch">
          <Link href="/doctor/join" className="btn btn-primary btn-pop h-14 text-base">
            Join as a doctor <ArrowUpRight className="size-5" />
          </Link>
          <Link href="/admin/login" className="btn btn-ghost h-14 text-base">
            Clinic dashboard sign in
          </Link>
        </div>
      </div>
    </div>
  );
}
