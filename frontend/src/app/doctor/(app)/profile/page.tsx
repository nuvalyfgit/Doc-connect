"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowRight, ExternalLink, FileText, MapPin, ShieldCheck } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { useToast } from "@/components/providers";
import { Avatar, PageLoader, Spinner, StatusPill } from "@/components/ui";
import { api, ApiError, patch } from "@/lib/api";
import { rupees, shortDay } from "@/lib/format";
import type { Doctor, Onboarding } from "@/lib/types";
import { DOC_LABEL, gatePill, GATE_LABEL, LINK_LABEL, WEEKDAYS } from "@/lib/verification";

type Stats = { today_total: number; today_done: number; upcoming: number; month_earnings: number; rating: number | null; review_count: number; on_time_pct: number | null; patients_seen: number; week: { date: string; count: number }[] };

export default function Profile() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: d } = useQuery({ queryKey: ["doctor-me"], queryFn: () => api<Doctor & { email: string }>("/api/doctor/me") });
  const { data: st } = useQuery({ queryKey: ["doctor-stats"], queryFn: () => api<Stats>("/api/doctor/stats") });
  // Same key as the verification page, so the two share one copy (product review 3.7).
  const { data: ob } = useQuery({ queryKey: ["doctor-onboarding"], queryFn: () => api<Onboarding>("/api/doctor/onboarding") });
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
      {ob && <Submitted ob={ob} />}
    </DoctorPage>
  );
}

/** Hours as "Mon 10:00–13:00, Wed 17:00–20:00". */
function hours(rules: Onboarding["workplaces"][number]["practice"]["rules"]) {
  return rules.map((r) => `${WEEKDAYS[r.weekday]} ${r.start_time}–${r.end_time}`).join(", ");
}

/**
 * Everything the doctor submitted and where each check stands (product review 3.7).
 * Read-only: changes go through the verification page, which knows what each change
 * sends back for review.
 */
function Submitted({ ob }: { ob: Onboarding }) {
  const id = ob.identity;
  if (!id) return null;
  const status = ob.profile.status;
  const rows: [string, string][] = [
    ["Name", id.full_name],
    ["Department", id.specialty],
    ["Qualifications", id.title],
    ["Registration ID", id.registration_no],
    ["Council", id.council],
    ["Year of registration", id.registration_year ? String(id.registration_year) : "—"],
    ["Experience", `${id.experience_years} years`],
    ["Email", id.email ?? "—"],
  ];
  return (
    <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_1fr]">
      <section className="rounded-2xl border border-line bg-white p-6">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="display text-xl font-bold">Registration and verification</h2>
          <StatusPill status={gatePill(status)} label={GATE_LABEL[status] ?? status} />
          <Link href="/doctor/onboarding" className="btn btn-ghost btn-sm ml-auto">Change <ArrowRight className="size-4" /></Link>
        </div>
        {ob.profile.note && status !== "verified" && <p className="mt-3 rounded-xl bg-[#fffbeb] px-3 py-2 text-sm text-warn">{ob.profile.note}</p>}
        <dl className="mt-5 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
          {rows.map(([k, v]) => (
            <div key={k} className="min-w-0"><dt className="eyebrow text-ink-3">{k}</dt><dd className="mt-0.5 break-words font-semibold">{v}</dd></div>
          ))}
        </dl>
        <div className="mt-5 border-t border-line pt-4">
          <div className="eyebrow text-ink-3">Documents on file</div>
          {ob.documents.length ? (
            <ul className="mt-2 space-y-1.5 text-sm">
              {ob.documents.map((d) => (
                <li key={d.id} className="flex items-center gap-2">
                  <FileText className="size-4 shrink-0 text-ink-3" />
                  <span className="min-w-0 flex-1 truncate">{DOC_LABEL[d.kind] ?? d.kind}</span>
                  {d.url ? <a href={d.url} target="_blank" rel="noreferrer" className="text-xs font-semibold text-brand">View</a> : <span className="text-xs text-ink-3">Admins only</span>}
                </li>
              ))}
            </ul>
          ) : <p className="mt-2 text-sm text-ink-3">None yet.</p>}
        </div>
        {status === "verified" && <p className="mt-4 text-xs text-ink-3">Changing your council or registration ID sends your profile back for review.</p>}
      </section>

      <section className="rounded-2xl border border-line bg-white p-6">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="display text-xl font-bold">Where you consult</h2>
          <Link href="/doctor/onboarding" className="btn btn-ghost btn-sm ml-auto">Edit facilities, hours and fees <ArrowRight className="size-4" /></Link>
        </div>
        {ob.workplaces.length ? (
          <ul className="mt-4 space-y-3">
            {ob.workplaces.map((w) => (
              <li key={w.id} className="rounded-2xl border border-line p-4">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="font-bold">{w.clinic.name} {w.bookable && <span className="eyebrow ml-1 text-brand">· bookable</span>}</div>
                    <div className="flex items-start gap-1 text-sm text-ink-3"><MapPin className="mt-0.5 size-3.5 shrink-0" /> {w.clinic.address}, {w.district}, {w.state} {w.pincode}</div>
                  </div>
                  <div className="flex flex-col items-end gap-1 text-xs text-ink-3">
                    <span>Facility <StatusPill status={gatePill(w.status)} label={GATE_LABEL[w.status]} /></span>
                    <span>Reception <StatusPill status={gatePill(w.confirm_status)} label={LINK_LABEL[w.confirm_status]} /></span>
                  </div>
                </div>
                <div className="mt-3 grid gap-2 text-sm sm:grid-cols-[auto_1fr]">
                  <span className="text-ink-3">Fee</span><span className="num font-semibold">{w.practice.fee ? rupees(w.practice.fee) : "Not set"}</span>
                  <span className="text-ink-3">Hours</span><span className="font-semibold">{w.practice.rules.length ? hours(w.practice.rules) : "Not set"}</span>
                </div>
                {w.note && <p className="mt-3 rounded-xl bg-[#fffbeb] px-3 py-2 text-sm text-warn">{w.note}</p>}
              </li>
            ))}
          </ul>
        ) : <p className="mt-4 text-sm text-ink-3">No facilities yet.</p>}
      </section>
    </div>
  );
}
