"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, BellRing, Building2, FileText, Video } from "lucide-react";
import { cx, Empty, PageLoader, StatusPill, Token } from "@/components/ui";
import { api, del, put } from "@/lib/api";
import { dayLabel, rupees, time12, todayIso } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Appointment } from "@/lib/types";

const ACTIVE = ["confirmed", "checked_in", "in_consult"];
const PAGE = 20;

export default function MyAppointments() {
  const { data: me } = useMe("patient", { required: true });
  const [tab, setTab] = useState<"upcoming" | "past">("upcoming");
  // Product review 2.4: only the upcoming visits load on arrival; the history loads
  // when its tab is opened, a page at a time.
  const up = useQuery({
    queryKey: ["my-appointments", "upcoming"],
    queryFn: () => api<Appointment[]>("/api/patient/appointments?scope=upcoming"),
    enabled: !!me,
  });
  const hist = useInfiniteQuery({
    queryKey: ["my-appointments", "past"],
    queryFn: ({ pageParam }) => api<Appointment[]>(`/api/patient/appointments?scope=past&limit=${PAGE}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, all) => (last.length === PAGE ? all.length * PAGE : undefined),
    enabled: !!me && tab === "past",
  });

  const today = todayIso();
  const upcoming = [...(up.data ?? [])].sort((a, b) => (a.visit_date + (a.start_at ?? "")).localeCompare(b.visit_date + (b.start_at ?? "")));
  const past = hist.data?.pages.flat() ?? [];
  const list = tab === "upcoming" ? upcoming : past;
  const isLoading = tab === "upcoming" ? up.isLoading : hist.isLoading;
  const next = upcoming[0];

  return (
    <div className="mx-auto max-w-5xl px-4 pt-10 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="eyebrow text-brand">Hi {me?.full_name.split(" ")[0] ?? "there"}</div>
          <h1 className="display mt-2 text-5xl font-extrabold sm:text-4xl">Your visits</h1>
        </div>
        <Link href="/doctors" className="btn btn-primary">Book a doctor <ArrowRight className="size-4" /></Link>
      </div>

      {next && next.visit_date === today && (
        <Link href={`/appointments/${next.id}`} className="mt-8 flex flex-wrap items-center gap-6 rounded-xl bg-brand-800 p-6 text-white transition hover:bg-brand-900">
          <span className="relative flex size-3">
            <span className="absolute inset-0 animate-ping-slow rounded-full bg-lime" />
            <span className="relative size-3 rounded-full bg-lime" />
          </span>
          <div className="flex-1">
            <div className="eyebrow text-lime">Today · live queue</div>
            <div className="display mt-1 text-2xl font-bold">{next.doctor?.name} at {time12(next.start_at)}</div>
          </div>
          <span className="btn btn-lime">Track my place <ArrowRight className="size-4" /></span>
        </Link>
      )}

      <Waitlist />
      <EmrConsent />

      <div className="mt-10 flex gap-6 border-b border-line">
        {(["upcoming", "past"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={cx("-mb-px border-b-2 pb-3 text-sm font-bold capitalize", tab === t ? "border-line text-ink" : "border-transparent text-ink-3")}>
            {t} <span className="num ml-1 text-ink-3">{t === "upcoming" ? (up.data ? upcoming.length : "") : hist.data ? `${past.length}${hist.hasNextPage ? "+" : ""}` : ""}</span>
          </button>
        ))}
      </div>

      <div className="mt-6 space-y-3">
        {isLoading || !me ? (
          <PageLoader />
        ) : list.length ? (
          list.map((a, i) => (
            <Link
              key={a.id}
              href={`/appointments/${a.id}`}
              className="group grid animate-rise grid-cols-[auto_1fr] items-center gap-5 rounded-xl border border-line bg-white p-4 transition hover:border-brand sm:grid-cols-[auto_1fr_auto] sm:p-5"
              style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}
            >
              <div className={cx("grid h-20 w-20 place-items-center rounded-2xl", ACTIVE.includes(a.status) ? "bg-brand text-white" : "bg-mint-50 text-ink-2")}>
                <div className="text-center">
                  <div className="eyebrow !text-[9px] opacity-70">Token</div>
                  <Token n={a.token_no} className="text-3xl leading-none" />
                </div>
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="display truncate text-xl font-bold">{a.doctor?.name}</span>
                  <StatusPill status={a.status} />
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-3">
                  <span className="font-semibold text-ink-2">{dayLabel(a.visit_date)}{a.start_at ? `, ${time12(a.start_at)}` : ""}</span>
                  <span className="flex items-center gap-1">{a.mode === "video" ? <Video className="size-3.5" /> : <Building2 className="size-3.5" />}{a.mode === "video" ? "Video" : a.clinic?.locality}</span>
                  <span>for {a.patient.name}</span>
                  {a.has_prescription && <span className="flex items-center gap-1 text-brand"><FileText className="size-3.5" /> Prescription</span>}
                </div>
              </div>
              <div className="hidden items-center gap-4 sm:flex">
                <span className="num font-bold">{rupees(a.fee)}</span>
                <ArrowRight className="size-5 text-ink-3 transition group-hover:translate-x-1 group-hover:text-ink" />
              </div>
            </Link>
          ))
        ) : (
          <Empty
            title={tab === "upcoming" ? "Nothing booked" : "No past visits yet"}
            body={tab === "upcoming" ? "Find a doctor and pick a slot. Your live ticket shows up here." : "Completed visits and prescriptions will live here."}
            action={<Link href="/doctors" className="btn btn-primary">Find a doctor</Link>}
          />
        )}
        {tab === "past" && hist.hasNextPage && (
          <button onClick={() => hist.fetchNextPage()} disabled={hist.isFetchingNextPage} className="btn btn-ghost w-full">
            {hist.isFetchingNextPage ? "Loading…" : "Show older visits"}
          </button>
        )}
      </div>
    </div>
  );
}

type WaitEntry = { id: number; practice_id: number; doctor_id: number; doctor_name: string; mode: string; latest_date: string; profile: { name: string }; last_notified_at: string | null };

function Waitlist() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["waitlist"], queryFn: () => api<WaitEntry[]>("/api/patient/waitlist") });
  const leave = useMutation({ mutationFn: (id: number) => del(`/api/patient/waitlist/${id}`), onSuccess: () => qc.invalidateQueries({ queryKey: ["waitlist"] }) });
  if (!data?.length) return null;
  return (
    <section className="mt-8 rounded-xl border border-dashed border-mint-300 bg-mint-50/60 p-5">
      <div className="flex items-center gap-2"><BellRing className="size-4 text-brand" /><h2 className="font-bold">Waiting for an earlier slot</h2></div>
      <ul className="mt-3 space-y-2">
        {data.map((w) => (
          <li key={w.id} className="flex flex-wrap items-center gap-3 rounded-2xl bg-white px-4 py-3 text-sm">
            <Link href={`/doctors/${w.doctor_id}?practice=${w.practice_id}`} className="font-bold hover:text-brand">{w.doctor_name}</Link>
            <span className="text-ink-3">for {w.profile.name} · any slot up to {dayLabel(w.latest_date)}{w.mode === "video" ? " · video" : ""}</span>
            {w.last_notified_at && <span className="chip">Pinged {dayLabel(w.last_notified_at)}</span>}
            <button onClick={() => leave.mutate(w.id)} className="ml-auto text-xs font-semibold text-ink-3 hover:text-danger">Stop waiting</button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Optional: let the clinic's NuvaLyf EMR receive this patient's visits and prescriptions. */
function EmrConsent() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["consents"], queryFn: () => api<Record<string, boolean>>("/api/patient/consents") });
  const set = useMutation({
    mutationFn: (on: boolean) => put<Record<string, boolean>>("/api/patient/consents", { emr_sync: on }),
    onSuccess: (r) => qc.setQueryData(["consents"], r),
  });
  if (!data) return null;
  return (
    <section className="mt-8 mb-12 flex flex-wrap items-center gap-4 rounded-xl border border-line bg-white p-5">
      <div className="min-w-0 flex-1">
        <h2 className="font-bold">Share my visits with my clinic&apos;s records</h2>
        <p className="mt-1 text-sm text-ink-3">If your clinic uses NuvaLyf EMR, your bookings and prescriptions are added to your file there. You can turn this off any time.</p>
      </div>
      <label className="flex cursor-pointer items-center gap-2 text-sm font-semibold">
        <input type="checkbox" checked={!!data.emr_sync} disabled={set.isPending} onChange={(e) => set.mutate(e.target.checked)} className="size-4" />
        {data.emr_sync ? "On" : "Off"}
      </label>
    </section>
  );
}
