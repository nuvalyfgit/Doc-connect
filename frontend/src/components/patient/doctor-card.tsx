import Link from "next/link";
import { Building2, Clock, ShieldCheck, Star, Video } from "lucide-react";
import { Avatar, cx } from "@/components/ui";
import { dayLabel, rupees, time12 } from "@/lib/format";
import type { Doctor } from "@/lib/types";

export function OnTimeChip({ pct }: { pct: number | null }) {
  if (pct === null) return null;
  const good = pct >= 80;
  return (
    <span className={cx("chip", !good && "bg-[#fffbeb] text-warn")} title="Share of booked visits that started within 15 minutes of the slot">
      <Clock className="size-3.5" /> {good ? "Usually on time" : "Often runs late"} · <span className="num">{pct}%</span>
    </span>
  );
}

export function DoctorCard({ d, index = 0 }: { d: Doctor; index?: number }) {
  return (
    <article
      className="group grid animate-rise gap-5 rounded-xl border border-line bg-white p-5 transition hover:border-brand hover:shadow-[6px_6px_0_0_var(--color-mint-200)] sm:p-6 lg:grid-cols-[1fr_auto]"
      style={{ animationDelay: `${Math.min(index, 8) * 50}ms` }}
    >
      <div className="flex gap-4">
        <Link href={`/doctors/${d.id}`} className="shrink-0">
          <Avatar name={d.name} size={72} />
        </Link>
        <div className="min-w-0">
          <Link href={`/doctors/${d.id}`} className="flex items-center gap-1.5">
            <h3 className="display truncate text-2xl font-bold group-hover:text-brand">{d.name}</h3>
            <ShieldCheck className="size-4 shrink-0 text-brand" aria-label="Registration verified" />
          </Link>
          <div className="mt-0.5 text-sm text-ink-2">
            {d.specialty.name} · {d.experience_years} yrs · <span className="text-ink-3">{d.title}</span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <OnTimeChip pct={d.on_time_pct} />
            {d.rating !== null && (
              <span className="chip bg-white ring-1 ring-line">
                <Star className="size-3.5 fill-brand text-brand" /> <span className="num">{d.rating}</span>
                <span className="font-medium text-ink-3">({d.review_count})</span>
              </span>
            )}
            {d.languages.slice(0, 3).map((l) => (
              <span key={l} className="chip bg-white font-medium text-ink-2 ring-1 ring-line">{l}</span>
            ))}
          </div>
        </div>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-2 lg:w-[400px] lg:grid-cols-1">
        {d.practices.map((p) => (
          <div key={p.id} className="rounded-2xl bg-mint-50 p-3.5">
            <div className="flex items-center justify-between gap-2 text-sm">
              <span className="flex min-w-0 items-center gap-2 font-semibold">
                {p.mode === "video" ? <Video className="size-4 shrink-0 text-brand" /> : <Building2 className="size-4 shrink-0 text-brand" />}
                <span className="truncate">{p.mode === "video" ? "Video consult" : `${p.clinic?.name}, ${p.clinic?.locality}`}</span>
              </span>
              <span className="num shrink-0 font-bold">{rupees(p.fee)}</span>
            </div>
            {p.next_slots && p.next_slots.length > 0 ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-xs font-semibold text-ink-3">{dayLabel(p.next_slots[0])}</span>
                {p.next_slots.map((s) => (
                  <Link
                    key={s}
                    href={`/doctors/${d.id}?practice=${p.id}&slot=${encodeURIComponent(s)}`}
                    className="num rounded-lg border border-brand/25 bg-white px-2.5 py-1 text-xs font-bold text-brand-700 transition hover:border-brand hover:bg-brand hover:text-white"
                  >
                    {time12(s)}
                  </Link>
                ))}
              </div>
            ) : (
              <div className="mt-2 text-xs text-ink-3">No free slots this week</div>
            )}
          </div>
        ))}
      </div>
    </article>
  );
}
