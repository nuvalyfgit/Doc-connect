"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { AdminTitle, useAdmin } from "@/components/admin/shell";
import { cx, PageLoader, StatusPill, Token } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { useToast } from "@/components/providers";
import { rupees, shortDay, time12 } from "@/lib/format";
import type { Appointment } from "@/lib/types";

type Overview = {
  today: number; live_now: number; waiting_now: number; revenue_30d: number; doctors: number;
  /** Doctors in the "To review" tab: waiting on an admin. */
  pending_verification: number;
  /** Not yet visible to patients, but waiting on the doctor (documents) or the facility's reception. */
  pending_waiting: number;
  clinics: number; patients: number | null; drop_rate_30d: number; by_mode_30d: Record<string, number>;
  daily: { date: string; booked: number; completed: number }[];
};

export default function AdminOverview() {
  const { data: admin } = useAdmin();
  const { data: o } = useQuery({ queryKey: ["admin-overview"], queryFn: () => api<Overview>("/api/admin/overview"), refetchInterval: 30_000 });
  const { data: today } = useQuery({ queryKey: ["admin-appts", "today", "", "", ""], queryFn: () => api<Appointment[]>("/api/admin/appointments?scope=today"), refetchInterval: 30_000 });
  if (!o) return <PageLoader />;

  const max = Math.max(1, ...o.daily.map((d) => d.booked));
  const video = o.by_mode_30d.video ?? 0;
  const clinic = o.by_mode_30d.in_clinic ?? 0;
  const videoPct = video + clinic ? Math.round((100 * video) / (video + clinic)) : 0;
  const active = (today ?? []).filter((a) => ["confirmed", "checked_in", "in_consult"].includes(a.status));

  return (
    <>
      <AdminTitle title={admin?.clinic ? admin.clinic.name : "Platform overview"} sub={admin?.clinic ? `${admin.clinic.locality}, ${admin.clinic.city}` : `${o.clinics} clinics · ${o.patients ?? 0} patient accounts`} />

      <Closures />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative overflow-hidden rounded-xl bg-brand-900 p-6 text-white lg:row-span-2">
          <div className="dot-grid-dark absolute inset-0" />
          <div className="relative">
            <div className="eyebrow flex items-center gap-2 text-lime"><span className="size-1.5 animate-pulse rounded-full bg-lime" /> Right now</div>
            <div className="display mt-4 text-8xl font-extrabold">{o.live_now}</div>
            <div className="text-white/60">in consult</div>
            <div className="display mt-6 text-5xl font-extrabold text-lime">{o.waiting_now}</div>
            <div className="text-white/60">waiting with a live ETA</div>
            <Link href="/admin/bookings" className="btn btn-lime btn-sm mt-8">Today&apos;s board <ArrowRight className="size-4" /></Link>
          </div>
        </div>
        {[
          ["Booked today", String(o.today), null],
          ["Revenue, 30 days", rupees(o.revenue_30d), "completed visits"],
          ["Verified doctors", String(o.doctors), null],
          ["Pending verification", String(o.pending_verification), o.pending_verification ? "needs review" : "all clear"],
          ["Cancel + no-show", `${o.drop_rate_30d}%`, "last 30 days"],
          ["Video share", `${videoPct}%`, `${video} of ${video + clinic} visits`],
        ].map(([l, v, s]) => (
          <div key={l} className={cx("rounded-xl border border-line p-6", l === "Pending verification" && o.pending_verification ? "border-warn bg-[#fffbeb]" : "bg-white")}>
            <div className="eyebrow text-ink-3">{l}</div>
            <div className="num mt-2 text-4xl font-bold">{v}</div>
            {s && <div className="mt-1 text-xs text-ink-3">{s}</div>}
            {l === "Pending verification" && o.pending_waiting > 0 && (
              <div className="mt-1 text-xs text-ink-3">
                {o.pending_waiting} more waiting on the doctor or their facility (Needs documents / Verified tabs)
              </div>
            )}
            {l === "Pending verification" && o.pending_verification > 0 && admin?.is_super && <Link href="/admin/doctors?queue=review" className="mt-3 inline-flex items-center gap-1 text-sm font-bold text-warn">Review <ArrowUpRight className="size-4" /></Link>}
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <section className="rounded-xl border border-line p-6">
          <div className="flex items-center justify-between">
            <h2 className="display text-2xl font-bold">Last 14 days</h2>
            <div className="flex gap-4 text-xs font-semibold text-ink-3">
              <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-brand" /> Completed</span>
              <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-mint-200" /> Booked</span>
            </div>
          </div>
          <div className="mt-6 flex h-56 items-end gap-1.5 sm:gap-2.5">
            {o.daily.map((d, i) => {
              const sd = shortDay(d.date);
              const last = i === o.daily.length - 1;
              return (
                <div key={d.date} className="group relative flex flex-1 flex-col items-center gap-2">
                  <div className="pointer-events-none absolute -top-9 z-10 hidden whitespace-nowrap rounded-lg bg-ink px-2 py-1 text-xs font-semibold text-white group-hover:block">
                    {d.completed}/{d.booked}
                  </div>
                  <div className="relative flex w-full flex-col justify-end overflow-hidden rounded-t-lg bg-mint-200" style={{ height: `${(d.booked / max) * 190 + 3}px` }}>
                    <div className={cx("w-full", last ? "bg-ink" : "bg-brand")} style={{ height: `${d.booked ? (d.completed / d.booked) * 100 : 0}%` }} />
                  </div>
                  <span className={cx("num text-[10px]", last ? "font-bold text-ink" : "text-ink-3")}>{sd.date}</span>
                </div>
              );
            })}
          </div>
        </section>

        <section className="rounded-xl border border-line p-6">
          <div className="flex items-center justify-between">
            <h2 className="display text-2xl font-bold">Still to come today</h2>
            <span className="num text-sm text-ink-3">{active.length}</span>
          </div>
          <ul className="mt-4 divide-y divide-line">
            {active.slice(0, 7).map((a) => (
              <li key={a.id} className="flex items-center gap-3 py-2.5">
                <Token n={a.token_no} className="w-9 text-brand" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-bold">{a.patient.name}</div>
                  <div className="truncate text-xs text-ink-3">{a.doctor?.name} · {a.start_at ? time12(a.start_at) : "walk-in"}</div>
                </div>
                <StatusPill status={a.status} />
              </li>
            ))}
            {!active.length && <li className="py-8 text-center text-sm text-ink-3">Nothing left for today.</li>}
          </ul>
        </section>
      </div>
    </>
  );
}

type Closure = { practice_id: number; doctor: string; clinic: string; reason: string | null; closed_at: string };

/** Clinic days a doctor closed today. Only an admin can reopen them. */
function Closures() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["admin-closures"], queryFn: () => api<Closure[]>("/api/admin/closures"), refetchInterval: 60_000 });
  const reopen = useMutation({
    mutationFn: (pid: number) => post(`/api/admin/closures/${pid}/reopen`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-closures"] });
      toast("Reopened. The doctor can start the session again. Cancelled bookings stay cancelled.");
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't reopen", "err"),
  });
  if (!data?.length) return null;
  return (
    <div className="mb-4 rounded-xl border border-[#fecaca] bg-[#fef2f2] p-4">
      <div className="eyebrow mb-2 text-danger">Closed today</div>
      <ul className="space-y-2">
        {data.map((c) => (
          <li key={c.practice_id} className="flex flex-wrap items-center gap-3 text-sm">
            <span className="font-bold">{c.doctor}</span>
            <span className="text-ink-2">{c.clinic} · closed {time12(c.closed_at)}{c.reason ? ` · ${c.reason}` : ""}</span>
            <button
              onClick={() => { if (window.confirm(`Reopen ${c.doctor}'s clinic for today?`)) reopen.mutate(c.practice_id); }}
              disabled={reopen.isPending}
              className="btn btn-ghost btn-sm ml-auto"
            >Reopen</button>
          </li>
        ))}
      </ul>
    </div>
  );
}
