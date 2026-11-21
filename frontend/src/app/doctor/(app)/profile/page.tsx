"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ExternalLink, ShieldCheck } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { useToast } from "@/components/providers";
import { Avatar, PageLoader, Spinner, StatusPill } from "@/components/ui";
import { api, ApiError, patch } from "@/lib/api";
import { rupees, shortDay } from "@/lib/format";
import type { Doctor } from "@/lib/types";

type Stats = { today_total: number; today_done: number; upcoming: number; month_earnings: number; rating: number | null; review_count: number; on_time_pct: number | null; patients_seen: number; week: { date: string; count: number }[] };

export default function Profile() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: d } = useQuery({ queryKey: ["doctor-me"], queryFn: () => api<Doctor & { email: string }>("/api/doctor/me") });
  const { data: st } = useQuery({ queryKey: ["doctor-stats"], queryFn: () => api<Stats>("/api/doctor/stats") });
  const save = useMutation({
    mutationFn: (body: object) => patch("/api/doctor/me", body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["doctor-me"] }); toast("Profile updated"); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't save", "err"),
  });
  if (!d) return <PageLoader />;
  const max = Math.max(1, ...(st?.week.map((w) => w.count) ?? [1]));

  return (
    <DoctorPage title="Profile & numbers" actions={d.verification_status === "verified" && <Link href={`/doctors/${d.id}`} target="_blank" className="btn btn-ghost btn-sm">Public profile <ExternalLink className="size-4" /></Link>}>
      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["This month", rupees(st?.month_earnings ?? 0)],
              ["On time", d.on_time_pct !== null ? `${d.on_time_pct}%` : "—"],
              ["Rating", d.rating !== null ? `${d.rating} (${d.review_count})` : "—"],
              ["Upcoming", String(st?.upcoming ?? 0)],
            ].map(([l, v]) => (
              <div key={l} className="rounded-2xl border border-line bg-white p-4">
                <div className="eyebrow text-ink-3">{l}</div>
                <div className="num mt-1 text-xl font-bold">{v}</div>
              </div>
            ))}
          </div>
          <div className="rounded-2xl border border-line bg-white p-6">
            <div className="eyebrow text-ink-3">Visits, last 7 days</div>
            <div className="mt-5 flex h-44 items-end gap-3">
              {st?.week.map((w) => {
                const sd = shortDay(w.date);
                return (
                  <div key={w.date} className="flex flex-1 flex-col items-center gap-2">
                    <span className="num text-xs font-bold text-ink-2">{w.count}</span>
                    <div className="w-full rounded-t-xl bg-brand transition-all" style={{ height: `${(w.count / max) * 120 + 4}px` }} />
                    <span className="eyebrow !text-[10px] text-ink-3">{sd.dow}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
            save.mutate({ title: f.title, bio: f.bio, experience_years: Number(f.experience_years), languages: f.languages.split(",").map((l) => l.trim()).filter(Boolean) });
          }}
          className="space-y-4 rounded-2xl border border-line bg-white p-6"
        >
          <div className="flex items-center gap-4">
            <Avatar name={d.name} size={64} />
            <div>
              <div className="display text-2xl font-bold">{d.name}</div>
              <div className="flex items-center gap-2 text-sm text-ink-3">
                <ShieldCheck className="size-4 text-brand" /> <span className="num">{d.registration_no}</span> <StatusPill status={d.verification_status} />
              </div>
            </div>
          </div>
          <label className="block"><span className="label">Qualifications</span><input name="title" defaultValue={d.title} className="field" /></label>
          <label className="block"><span className="label">Years of experience</span><input name="experience_years" type="number" min={0} defaultValue={d.experience_years} className="field num" /></label>
          <label className="block"><span className="label">Languages (comma separated)</span><input name="languages" defaultValue={d.languages.join(", ")} className="field" /></label>
          <label className="block"><span className="label">About you</span><textarea name="bio" rows={5} defaultValue={d.bio} className="field" /></label>
          <button disabled={save.isPending} className="btn btn-primary">{save.isPending ? <Spinner className="text-white" /> : "Save profile"}</button>
        </form>
      </div>
    </DoctorPage>
  );
}
