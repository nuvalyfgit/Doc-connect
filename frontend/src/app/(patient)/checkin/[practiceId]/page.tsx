"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, DoorOpen, MapPin, Users } from "lucide-react";
import { useToast } from "@/components/providers";
import { Avatar, PageLoader, Spinner, Token } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { time12, todayIso } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Appointment, ClinicQueue, Profile } from "@/lib/types";

/** Reached by scanning the QR at the clinic door or on the waiting-room TV. */
export default function CheckIn() {
  const { practiceId } = useParams<{ practiceId: string }>();
  const pid = Number(practiceId);
  const router = useRouter();
  const toast = useToast();
  const qc = useQueryClient();
  const { data: me, isLoading: meLoading } = useMe("patient");
  const [profileId, setProfileId] = useState<number | null>(null);
  const [reason, setReason] = useState("");

  const { data: q, error } = useQuery({ queryKey: ["tv", practiceId], queryFn: () => api<ClinicQueue>(`/api/clinic-queue/${practiceId}`), refetchInterval: 15_000 });
  const { data: appts } = useQuery({ queryKey: ["my-appointments", "upcoming"], queryFn: () => api<Appointment[]>("/api/patient/appointments?scope=upcoming"), enabled: !!me });
  const { data: profiles } = useQuery({ queryKey: ["profiles"], queryFn: () => api<Profile[]>("/api/patient/profiles"), enabled: !!me });
  useEffect(() => { if (profiles && profileId === null) setProfileId(profiles.find((p) => p.relation === "self")?.id ?? profiles[0]?.id ?? null); }, [profiles, profileId]);

  const today = todayIso();
  const mine = (appts ?? []).filter((a) => a.practice_id === pid && a.visit_date === today && ["confirmed", "checked_in", "in_consult"].includes(a.status));

  const go = (a: Appointment) => {
    qc.invalidateQueries({ queryKey: ["my-appointments"] });
    router.push(`/appointments/${a.id}`);
  };
  const checkIn = useMutation({
    mutationFn: (id: number) => post<Appointment>(`/api/patient/appointments/${id}/check-in`),
    onSuccess: (a) => { toast(`Checked in. Token ${a.token_no}`); go(a); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't check in", "err"),
  });
  const join = useMutation({
    mutationFn: () => post<Appointment>("/api/patient/walk-in", { practice_id: pid, profile_id: profileId, reason }),
    onSuccess: (a) => { toast(`You're in the line. Token W${a.token_no - 100}`); go(a); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't join", "err"),
  });

  if (error) return <div className="mx-auto max-w-md px-6 py-24 text-center"><h1 className="display text-3xl font-bold">This QR code isn&apos;t valid</h1><p className="mt-2 text-ink-3">Please ask at the front desk.</p></div>;
  if (!q || meLoading) return <PageLoader />;

  const here = `/checkin/${practiceId}`;

  return (
    <div className="mx-auto max-w-lg px-4 pb-10 pt-8">
      <div className="flex items-center gap-4">
        <Avatar name={q.doctor.name} size={56} />
        <div>
          <div className="eyebrow text-brand">Welcome to</div>
          <h1 className="display text-3xl font-extrabold leading-tight">{q.practice.clinic?.name}</h1>
          <div className="flex items-center gap-1 text-sm text-ink-3"><MapPin className="size-3.5" /> {q.doctor.name} · {q.practice.clinic?.locality}</div>
        </div>
      </div>

      {/* live strip */}
      <div className="mt-6 grid grid-cols-3 gap-2 rounded-xl bg-brand-900 p-4 text-white">
        <div><div className="eyebrow !text-[10px] text-white/50">Serving</div><div className="num text-3xl font-bold text-lime">{q.now_serving === null ? "--" : q.now_serving >= 100 ? `W${q.now_serving - 100}` : String(q.now_serving).padStart(2, "0")}</div></div>
        <div><div className="eyebrow !text-[10px] text-white/50">Waiting</div><div className="num text-3xl font-bold">{q.waiting}</div></div>
        <div><div className="eyebrow !text-[10px] text-white/50">Avg consult</div><div className="num text-3xl font-bold">{q.avg_consult_minutes}<span className="text-base">m</span></div></div>
      </div>
      {q.notice && <div className="mt-3 rounded-2xl bg-[#fffbeb] px-4 py-3 text-sm font-semibold text-warn">{q.notice}</div>}

      <div className="mt-8">
        {!me ? (
          <div className="space-y-3">
            <h2 className="display text-2xl font-bold">Sign in to check in or join the line</h2>
            <p className="text-ink-2">Then wait anywhere: your phone shows your place in line and when to walk in.</p>
            <Link href={`/login?next=${encodeURIComponent(here)}`} className="btn btn-primary h-12 w-full">Sign in <ArrowRight className="size-4" /></Link>
            <Link href={`/signup?next=${encodeURIComponent(here)}`} className="btn btn-ghost h-12 w-full">New here? Create an account</Link>
          </div>
        ) : mine.length > 0 ? (
          <div className="space-y-3">
            {mine.map((a) => (
              <div key={a.id} className="ticket p-5 [--cut:50%]">
                <div className="flex items-center justify-between gap-4">
                  <div>
                    <div className="eyebrow text-ink-3">{a.patient.name}</div>
                    <Token n={a.token_no} className="display text-6xl leading-none" />
                    <div className="mt-1 text-sm text-ink-3">{a.start_at ? `Booked for ${time12(a.start_at)}` : "Walk-in"}</div>
                  </div>
                  {a.status === "confirmed" ? (
                    <button onClick={() => checkIn.mutate(a.id)} disabled={checkIn.isPending} className="btn btn-primary btn-pop h-14 px-6 text-base">
                      {checkIn.isPending ? <Spinner className="text-white" /> : <><DoorOpen className="size-5" /> I&apos;m here</>}
                    </button>
                  ) : (
                    <Link href={`/appointments/${a.id}`} className="btn btn-ink h-12">
                      <CheckCircle2 className="size-4 text-lime" /> {a.status === "in_consult" ? "Your turn" : "Checked in"}
                    </Link>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : !q.open ? (
          <div className="card dot-grid p-6 text-center">
            <h2 className="display text-2xl font-bold">{q.closed ? "The clinic is closed today" : "The queue isn't open yet"}</h2>
            <p className="mt-2 text-ink-2">{q.closed ? "Sorry about that. You can book another day." : "Walk-ins can join once the doctor starts. Or book a slot now."}</p>
            <Link href={`/doctors/${q.doctor.id}?practice=${pid}`} className="btn btn-primary mt-5">Book a slot</Link>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-center gap-2"><Users className="size-5 text-brand" /><h2 className="display text-2xl font-bold">Join the line as a walk-in</h2></div>
            <p className="text-ink-2">No booking needed. You&apos;ll get a token and a live ETA, so you can wait outside or grab a coffee.</p>
            <label className="block">
              <span className="label">Who is this for?</span>
              <select value={profileId ?? ""} onChange={(e) => setProfileId(Number(e.target.value))} className="field">
                {profiles?.map((p) => <option key={p.id} value={p.id}>{p.name}{p.relation === "self" ? " (you)" : ` (${p.relation})`}</option>)}
              </select>
            </label>
            <label className="block">
              <span className="label">Reason <span className="font-normal text-ink-3">(optional)</span></span>
              <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} className="field" placeholder="e.g. skin allergy since yesterday" />
            </label>
            <button onClick={() => join.mutate()} disabled={join.isPending} className="btn btn-primary btn-pop h-14 w-full text-base">
              {join.isPending ? <Spinner className="text-white" /> : <>Get my token <ArrowRight className="size-5" /></>}
            </button>
            <p className="text-center text-xs text-ink-3">About {Math.round(q.waiting * q.avg_consult_minutes)} min wait right now · fee ₹{q.practice.fee} at the desk</p>
          </div>
        )}
      </div>
    </div>
  );
}
