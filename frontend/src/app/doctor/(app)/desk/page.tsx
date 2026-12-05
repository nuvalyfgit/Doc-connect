"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ConciergeBell, Mail, RotateCw, Trash2 } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { useToast } from "@/components/providers";
import { cx, PageLoader, Spinner } from "@/components/ui";
import { api, ApiError, del, post } from "@/lib/api";
import { dayLabel } from "@/lib/format";

type Member = { id: number; email: string; name: string | null; status: "invited" | "active" | "expired"; invited_at: string; accepted_at: string | null };
type Staff = { available: boolean; staff: Member[] };
type Changed = { staff: Member[]; dev_link?: string };

const STATUS: Record<Member["status"], [string, string]> = {
  active: ["Active", "bg-mint-100 text-brand-800"],
  invited: ["Invited", "bg-[#fffbeb] text-warn"],
  expired: ["Link expired", "bg-[#fef2f2] text-danger"],
};

/** The doctor's front-desk staff: invite, resend, remove (product review 4.1). */
export default function FrontDesk() {
  const qc = useQueryClient();
  const toast = useToast();
  const [email, setEmail] = useState("");
  const { data } = useQuery({ queryKey: ["doctor-desk"], queryFn: () => api<Staff>("/api/doctor/desk") });
  const done = (msg: string) => (r: Changed) => {
    qc.setQueryData<Staff>(["doctor-desk"], (old) => ({ available: old?.available ?? true, staff: r.staff }));
    // Development without SMTP only: the server hands the link back instead of emailing it.
    toast(r.dev_link ? `${msg} (dev: ${r.dev_link})` : msg);
  };
  const onError = (e: unknown) => toast(e instanceof ApiError ? e.message : "Something went wrong", "err");
  const invite = useMutation({
    mutationFn: () => post<Changed>("/api/doctor/desk", { email }),
    onSuccess: (r) => { done(`Invitation sent to ${email}`)(r); setEmail(""); },
    onError,
  });
  const resend = useMutation({ mutationFn: (m: Member) => post<Changed>(`/api/doctor/desk/${m.id}/resend`), onSuccess: done("Invitation sent again"), onError });
  const remove = useMutation({ mutationFn: (m: Member) => del<Changed>(`/api/doctor/desk/${m.id}`), onSuccess: done("Removed. They're signed out."), onError });
  if (!data) return <PageLoader />;

  return (
    <DoctorPage title="Front desk" eyebrow="Your receptionist">
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <section className="rounded-2xl border border-line bg-white p-6">
          <h2 className="display text-xl font-bold">People at your desk</h2>
          {data.staff.length === 0 ? (
            <p className="mt-3 text-sm text-ink-3">No one yet.</p>
          ) : (
            <ul className="mt-4 divide-y divide-line">
              {data.staff.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-bold">{m.name ?? m.email}</div>
                    <div className="truncate text-xs text-ink-3">
                      {m.name ? `${m.email} · ` : ""}
                      {m.accepted_at ? `Joined ${dayLabel(m.accepted_at.slice(0, 10))}` : `Invited ${dayLabel(m.invited_at.slice(0, 10))}`}
                    </div>
                  </div>
                  <span className={cx("eyebrow rounded-full px-2.5 py-1 !text-[10px]", STATUS[m.status][1])}>{STATUS[m.status][0]}</span>
                  {m.status !== "active" && data.available && (
                    <button onClick={() => resend.mutate(m)} disabled={resend.isPending} className="btn btn-ghost btn-sm"><RotateCw className="size-3.5" /> Resend</button>
                  )}
                  <button
                    onClick={() => window.confirm(`Remove ${m.name ?? m.email} from your desk? They lose access straight away.`) && remove.mutate(m)}
                    className="btn btn-ghost btn-sm text-danger"
                    aria-label={`Remove ${m.email}`}
                  ><Trash2 className="size-3.5" /></button>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-6 rounded-xl bg-mint-50 p-4 text-sm text-ink-2">
            <b>What they can do:</b> see today&apos;s line at your clinics, add walk-ins, mark patients arrived, no-show or cancelled,
            and post a running-late notice. <b>What they can&apos;t:</b> call patients in, see prescriptions or medical history,
            change your schedule, or close the day. Every action they take is recorded under their own name.
          </div>
        </section>

        <aside>
          {data.available ? (
            <form onSubmit={(e) => { e.preventDefault(); invite.mutate(); }} className="rounded-2xl border border-brand bg-white p-6">
              <div className="flex items-center gap-2 font-bold"><Mail className="size-5 text-brand" /> Invite by email</div>
              <p className="mt-1 text-sm text-ink-3">They get a link to set a password and sign in at the front desk. The link lasts 7 days.</p>
              <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" required placeholder="reception@yourclinic.in" className="field mt-4 h-11" />
              <button disabled={invite.isPending} className="btn btn-primary mt-3 w-full">{invite.isPending ? <Spinner className="text-white" /> : "Send invitation"}</button>
              <p className="mt-3 text-xs text-ink-3">Use a work email that isn&apos;t already a patient or doctor account. Up to 5 people.</p>
            </form>
          ) : (
            <div className="rounded-2xl border border-dashed border-line bg-white p-6">
              <div className="flex items-center gap-2 font-bold"><ConciergeBell className="size-5 text-ink-3" /> Not switched on yet</div>
              <p className="mt-2 text-sm text-ink-3">Front-desk accounts are coming soon. You&apos;ll be able to invite your receptionist from here.</p>
            </div>
          )}
        </aside>
      </div>
    </DoctorPage>
  );
}
