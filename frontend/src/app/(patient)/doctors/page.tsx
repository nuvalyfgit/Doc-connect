"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Building2, MapPin, Search, SlidersHorizontal, Video, X } from "lucide-react";
import { DoctorCard } from "@/components/patient/doctor-card";
import { cx, Empty, PageLoader } from "@/components/ui";
import { api, qs } from "@/lib/api";
import type { Doctor, Specialty } from "@/lib/types";

const SORTS = [
  { v: "best", l: "Best match" },
  { v: "soonest", l: "Soonest" },
  { v: "fee", l: "Lowest fee" },
  { v: "experience", l: "Most experience" },
];

function DoctorSearch() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const get = (k: string) => params.get(k) ?? "";
  const set = (patch: Record<string, string>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    router.replace(`${path}?${p.toString()}`, { scroll: false });
  };
  const [q, setQ] = useState(get("q"));
  useEffect(() => setQ(get("q")), [params]); // eslint-disable-line react-hooks/exhaustive-deps

  const { data: specs } = useQuery({ queryKey: ["specialties"], queryFn: () => api<Specialty[]>("/api/specialties") });
  // The city picker used to live only on the home page, which signed-in patients don't
  // pass through, so they had no way to change city (product review 2.9).
  const { data: cities } = useQuery({ queryKey: ["cities"], queryFn: () => api<{ city: string }[]>("/api/cities"), staleTime: 3_600_000 });
  const filters = {
    q: get("q"), specialty: get("specialty"), city: get("city"), mode: get("mode"), gender: get("gender"),
    max_fee: get("max_fee"), available_today: get("today") === "1", sort: get("sort") || "best",
  };
  const { data, isLoading } = useQuery({
    queryKey: ["doctors", filters],
    queryFn: () => api<{ count: number; results: Doctor[] }>(`/api/doctors${qs(filters)}`),
  });

  const spec = specs?.find((s) => s.slug === filters.specialty);
  const heading = spec ? `${spec.name}s` : filters.q ? `“${filters.q}”` : filters.mode === "video" ? "Video consults" : "All doctors";

  return (
    <div className="mx-auto max-w-7xl px-4 pb-10 pt-10 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-6">
        <div>
          <div className="eyebrow text-brand">{filters.city || "All cities"} · {data ? `${data.count} doctors` : "searching"}</div>
          <h1 className="display mt-2 text-5xl font-extrabold sm:text-4xl">{heading}</h1>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            set({ q, specialty: "" });
          }}
          className="flex w-full max-w-md items-center gap-2 rounded-full border border-line bg-white py-1.5 pl-4 pr-1.5"
        >
          <Search className="size-4 text-brand" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Symptom, specialty or doctor" className="h-9 flex-1 bg-transparent text-sm outline-none" />
          <button className="btn btn-primary btn-sm">Search</button>
        </form>
      </div>

      {/* filter bar */}
      <div className="scrollbar-none mt-8 flex items-center gap-2 overflow-x-auto pb-2">
        <SlidersHorizontal className="mr-1 size-4 shrink-0 text-ink-3" />
        <div className="flex shrink-0 rounded-full border border-line p-0.5">
          {[
            { v: "", l: "Any", i: null },
            { v: "in_clinic", l: "In clinic", i: Building2 },
            { v: "video", l: "Video", i: Video },
          ].map((m) => (
            <button key={m.v} onClick={() => set({ mode: m.v })} className={cx("flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm font-semibold", filters.mode === m.v ? "bg-ink text-white" : "text-ink-2")}>
              {m.i && <m.i className="size-3.5" />} {m.l}
            </button>
          ))}
        </div>
        <label className="relative flex shrink-0 items-center">
          <MapPin className="pointer-events-none absolute left-3 size-3.5 text-brand" />
          <span className="sr-only">City</span>
          <select
            value={filters.city}
            onChange={(e) => set({ city: e.target.value })}
            className={cx("h-9 rounded-full border bg-white pl-8 pr-3 text-sm font-semibold", filters.city ? "border-ink" : "border-line text-ink-2")}
          >
            <option value="">All cities</option>
            {filters.city && !cities?.some((c) => c.city === filters.city) && <option value={filters.city}>{filters.city}</option>}
            {cities?.map((c) => <option key={c.city} value={c.city}>{c.city}</option>)}
          </select>
        </label>
        <Toggle on={filters.available_today} onClick={() => set({ today: filters.available_today ? "" : "1" })}>Available today</Toggle>
        <Toggle on={filters.gender === "female"} onClick={() => set({ gender: filters.gender === "female" ? "" : "female" })}>Female doctor</Toggle>
        <Toggle on={filters.max_fee === "600"} onClick={() => set({ max_fee: filters.max_fee === "600" ? "" : "600" })}>Under ₹600</Toggle>
        <select value={filters.sort} onChange={(e) => set({ sort: e.target.value })} className="ml-auto h-9 shrink-0 rounded-full border border-line bg-white px-3 text-sm font-semibold">
          {SORTS.map((s) => <option key={s.v} value={s.v}>{s.l}</option>)}
        </select>
      </div>

      <div className="mt-6 grid gap-8 lg:grid-cols-[220px_1fr]">
        <aside className="hidden lg:block">
          <div className="eyebrow mb-3 text-ink-3">Specialty</div>
          <div className="sticky top-24 space-y-0.5">
            <button onClick={() => set({ specialty: "" })} className={cx("block w-full rounded-xl px-3 py-2 text-left text-sm font-semibold", !filters.specialty ? "bg-mint-100 text-brand-700" : "text-ink-2 hover:bg-mint-50")}>
              Everything
            </button>
            {specs?.map((s) => (
              <button key={s.slug} onClick={() => set({ specialty: s.slug, q: "" })} className={cx("flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm font-semibold", filters.specialty === s.slug ? "bg-mint-100 text-brand-700" : "text-ink-2 hover:bg-mint-50")}>
                {s.name} <span className="num text-xs text-ink-3">{s.doctor_count}</span>
              </button>
            ))}
          </div>
        </aside>
        <div className="space-y-4">
          {(filters.q || filters.specialty || filters.city || filters.mode || filters.available_today || filters.gender || filters.max_fee) && (
            <button onClick={() => router.replace(path)} className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink-3 hover:text-ink">
              <X className="size-4" /> Clear filters
            </button>
          )}
          {isLoading ? (
            <PageLoader />
          ) : data && data.results.length ? (
            data.results.map((d, i) => <DoctorCard key={d.id} d={d} index={i} />)
          ) : (
            <Empty title="No doctors match that yet" body="Try a different symptom, or switch to video consults, which work from any city." />
          )}
        </div>
      </div>
    </div>
  );
}

function Toggle({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} className={cx("h-9 shrink-0 rounded-full border px-3.5 text-sm font-semibold transition", on ? "border-brand bg-brand text-white" : "border-line bg-white text-ink-2 hover:border-brand")}>
      {children}
    </button>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<PageLoader />}>
      <DoctorSearch />
    </Suspense>
  );
}
