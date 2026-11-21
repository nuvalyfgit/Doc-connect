import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { DoctorCta, HeroSearch, LiveTicketDemo, ModeSwitch, QueueBoardDemo, SpecialtyMarquee, TrustCard } from "@/components/patient/landing";
import { serverGet as load } from "@/lib/server-api";

// Rendered per request (API data cached 5 min), so the build never depends on the API being awake.
export const dynamic = "force-dynamic";

export default async function Home() {
  const [specialties, cities, stats] = await Promise.all([
    load<{ name: string; slug: string; blurb: string; doctor_count: number }[]>("/api/specialties", []),
    load<{ city: string }[]>("/api/cities", []),
    load<{ doctors: number; clinics: number; visits: number; avg_rating: number | null }>("/api/stats", { doctors: 0, clinics: 0, visits: 0, avg_rating: null }),
  ]);

  return (
    <>
      {/* ------------------------------------------------ hero */}
      <section className="relative overflow-hidden">
        <div className="dot-grid absolute inset-0 [mask-image:linear-gradient(to_bottom,black,transparent_85%)]" />
        <div className="relative mx-auto grid max-w-7xl items-center gap-14 px-4 pb-24 pt-14 sm:px-6 lg:grid-cols-[1.35fr_1fr] lg:pt-20">
          <div className="animate-rise">
            <div className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-xs font-semibold text-ink-2">
              <span className="relative flex size-2">
                <span className="absolute inset-0 animate-ping-slow rounded-full bg-brand" />
                <span className="relative size-2 rounded-full bg-brand" />
              </span>
              Live queues at {stats.clinics} clinics · {stats.doctors} verified doctors
            </div>
            <h1 className="display mt-6 text-[clamp(2.5rem,5vw,4rem)] font-extrabold">
              Skip the{" "}
              waiting room.
              <br />
              <span className="text-brand">Not the doctor.</span>
            </h1>
            <p className="mt-6 max-w-xl text-lg text-ink-2">
              Book verified doctors in the clinic or on video, and watch your place in line move in real time. Leave home
              when it&apos;s actually your turn.
            </p>
            <div className="mt-9">
              <HeroSearch cities={cities.map((c) => c.city)} />
            </div>
          </div>
          <div className="relative py-10">
            <LiveTicketDemo />
          </div>
        </div>
      </section>

      {specialties.length > 0 && <SpecialtyMarquee items={specialties} />}

      {/* ------------------------------------------------ specialties grid */}
      <section className="mx-auto max-w-7xl px-4 py-24 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-6">
          <h2 className="display max-w-2xl text-5xl font-bold sm:text-4xl">Start with what hurts.</h2>
          <Link href="/doctors" className="btn btn-ghost">
            All doctors <ArrowRight className="size-4" />
          </Link>
        </div>
        <div className="mt-10 grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-5">
          {specialties.map((s, i) => (
            <Link
              key={s.slug}
              href={`/doctors?specialty=${s.slug}`}
              className={`group relative flex min-h-40 flex-col justify-between overflow-hidden rounded-xl border p-5 transition hover:-translate-y-1 ${
                i === 1 ? "border-brand bg-brand text-white" : "border-line bg-white hover:border-brand"
              }`}
            >
              <span className={`num text-xs ${i === 1 ? "text-white/60" : "text-ink-3"}`}>{String(i + 1).padStart(2, "0")}</span>
              <div>
                <div className="display text-2xl font-bold leading-tight">{s.name}</div>
                <div className={`mt-1 text-sm ${i === 1 ? "text-white/75" : "text-ink-3"}`}>{s.blurb}</div>
              </div>
              <ArrowRight className={`absolute right-5 top-5 size-5 -rotate-45 transition group-hover:rotate-0 ${i === 1 ? "text-lime" : "text-brand"}`} />
            </Link>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------ modes */}
      <section className="border-y border-line bg-mint-50">
        <div className="mx-auto max-w-7xl px-4 py-24 sm:px-6">
          <ModeSwitch />
        </div>
      </section>

      {/* ------------------------------------------------ live queue */}
      <section className="dot-grid-dark relative overflow-hidden bg-brand-800 text-white">
        <div className="mx-auto grid max-w-7xl items-center gap-14 px-4 py-24 sm:px-6 lg:grid-cols-2">
          <div>
            <div className="eyebrow text-lime">The queue, out in the open</div>
            <h2 className="display mt-4 text-5xl font-bold sm:text-5xl">
              &ldquo;Your 5:30&rdquo; should mean 5:30.
            </h2>
            <p className="mt-6 max-w-lg text-white/70">
              We measure how long each doctor actually takes, not the 15 minutes on paper, and count the walk-ins at the
              desk. Your ETA moves with the room, and we ping you when it shifts.
            </p>
            <dl className="mt-10 grid max-w-lg grid-cols-3 gap-6">
              {[
                ["Real", "consult times"],
                ["Walk-ins", "in the same line"],
                ["Pings", "when it shifts"],
              ].map(([a, b]) => (
                <div key={a} className="border-l-2 border-lime pl-4">
                  <dt className="display text-3xl font-bold">{a}</dt>
                  <dd className="text-sm text-white/60">{b}</dd>
                </div>
              ))}
            </dl>
          </div>
          <QueueBoardDemo />
        </div>
      </section>

      {/* ------------------------------------------------ trust */}
      <section className="mx-auto grid max-w-7xl items-center gap-16 px-4 py-24 sm:px-6 lg:grid-cols-2">
        <TrustCard />
        <div>
          <div className="eyebrow text-brand">Ranking you can read</div>
          <h2 className="display mt-4 text-5xl font-bold sm:text-4xl">No one pays to be on top.</h2>
          <p className="mt-5 max-w-lg text-ink-2">
            Results are ranked by how well a doctor matches, how often they start on time, and how soon they&apos;re free.
            Every card shows why it&apos;s there. Reviews come only from completed visits.
          </p>
          <ul className="mt-8 space-y-3">
            {["Every doctor's registration is checked before they go live", "On-time score from real visits, not star ratings", "Reviews only after a completed appointment"].map((t) => (
              <li key={t} className="flex items-center gap-3 font-semibold">
                <span className="grid size-6 place-items-center rounded-full bg-brand text-xs text-white">✓</span> {t}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-4 sm:px-6">
        <DoctorCta />
      </section>
    </>
  );
}
