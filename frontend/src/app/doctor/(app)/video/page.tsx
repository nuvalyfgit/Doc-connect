"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Ban, Check, Landmark, ShieldCheck, Video, VideoOff } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { useToast } from "@/components/providers";
import { PageLoader, Spinner } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { rupees } from "@/lib/format";

type VideoStatus = {
  available: boolean;
  terms_accepted: boolean;
  verified: boolean;
  practice: { id: number; fee: number; is_active: boolean } | null;
};

// What the Telemedicine Practice Guidelines, 2020 ask of the doctor, in plain words.
// The binding text is the doctor terms (/legal/doctor-terms).
const DUTIES: { icon: typeof Check; text: string }[] = [
  { icon: ShieldCheck, text: "Say who you are, and confirm who the patient is (and their age), at the start of every call." },
  { icon: Check, text: "The patient starting a video consult is their consent. Record the consultation in their record, as you would in person." },
  { icon: Ban, text: "Never prescribe Schedule X drugs, or anything under the NDPS Act, by video. List A medicines are fine at a first consult; List B only as a follow-up after an in-person visit." },
  { icon: VideoOff, text: "Don't record a consultation (audio, video or screen), or let anyone else, without the patient's explicit consent where the law allows it." },
  { icon: Check, text: "If the condition needs an examination, say so and ask the patient to come in." },
  { icon: Check, text: "Prescriptions carry your name, qualification and registration number. DocConnect adds them for you." },
];

/** Video consults: status, the duties, and switching them on (product review 3.8). */
export default function VideoConsults() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: s } = useQuery({ queryKey: ["doctor-video"], queryFn: () => api<VideoStatus>("/api/doctor/video") });
  const [agree, setAgree] = useState(false);
  const [fee, setFee] = useState("");
  const start = useMutation({
    mutationFn: () => post<{ id: number }>("/api/doctor/practices/video", { fee: Number(fee || 0), slot_minutes: 15, accept_terms: agree }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["doctor-video"] });
      qc.invalidateQueries({ queryKey: ["doctor-me"] });
      toast("Video consults added. Now set your hours on the Schedule page.");
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't switch video on", "err"),
  });
  if (!s) return <PageLoader />;

  return (
    <DoctorPage title="Video consults" eyebrow="See patients from home">
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <section className="rounded-2xl border border-line bg-white p-6">
          <h2 className="display text-xl font-bold">Your duties on video</h2>
          <p className="mt-1 text-sm text-ink-3">
            From the Telemedicine Practice Guidelines, 2020. The full text is in the{" "}
            <a href="/legal/doctor-terms" target="_blank" rel="noopener" className="font-semibold text-brand underline underline-offset-2">doctor terms</a>.
          </p>
          <ul className="mt-5 space-y-3">
            {DUTIES.map((d) => (
              <li key={d.text} className="flex items-start gap-3 text-sm">
                <d.icon className="mt-0.5 size-4 shrink-0 text-brand" />
                <span>{d.text}</span>
              </li>
            ))}
          </ul>
        </section>

        <aside className="space-y-4">
          {s.practice ? (
            <div className="rounded-2xl border border-line bg-white p-6">
              <div className="flex items-center gap-2 font-bold"><Video className="size-5 text-brand" /> You offer video consults</div>
              <p className="mt-2 text-sm text-ink-3">Fee {rupees(s.practice.fee)}. Telemedicine terms accepted.</p>
              <Link href="/doctor/schedule" className="btn btn-primary btn-sm mt-4">Set your video hours <ArrowRight className="size-4" /></Link>
            </div>
          ) : !s.available ? (
            <div className="rounded-2xl border border-dashed border-line bg-white p-6">
              <div className="flex items-center gap-2 font-bold"><VideoOff className="size-5 text-ink-3" /> Not switched on yet</div>
              <p className="mt-2 text-sm text-ink-3">
                Video consults open once our video service is connected. You&apos;ll get a notification, and can switch them on here.
              </p>
            </div>
          ) : (
            <form
              onSubmit={(e) => { e.preventDefault(); start.mutate(); }}
              className="rounded-2xl border border-brand bg-white p-6"
            >
              <div className="flex items-center gap-2 font-bold"><Video className="size-5 text-brand" /> Offer video consults</div>
              <label className="mt-4 block">
                <span className="label">Fee for a video consult (₹)</span>
                <input value={fee} onChange={(e) => setFee(e.target.value)} type="number" min={0} required className="field num" />
              </label>
              {!s.terms_accepted && (
                <label className="mt-4 flex items-start gap-2 text-sm text-ink-2">
                  <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-1" />
                  <span>I have read the duties above and the video section of the doctor terms, and will follow the Telemedicine Practice Guidelines, 2020.</span>
                </label>
              )}
              <button disabled={start.isPending || (!s.terms_accepted && !agree) || fee === ""} className="btn btn-primary mt-4 w-full">
                {start.isPending ? <Spinner className="text-white" /> : "Switch on video consults"}
              </button>
            </form>
          )}

          <div className="rounded-2xl border border-line bg-white p-6 text-sm">
            <div className="flex items-center gap-2 font-bold"><Landmark className="size-4 text-ink-3" /> Payouts</div>
            <p className="mt-2 text-ink-3">
              Online payments aren&apos;t live yet. When they are, we&apos;ll ask for your bank account here (with a verification
              step) before any video fee is paid out to you.
            </p>
          </div>
        </aside>
      </div>
    </DoctorPage>
  );
}
