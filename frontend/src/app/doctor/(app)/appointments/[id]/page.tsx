"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Check, Plus, Printer, Trash2 } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { PrescriptionSheet } from "@/components/prescription-sheet";
import { JoinVideoButton } from "@/components/video-call";
import { useToast } from "@/components/providers";
import { cx, PageLoader, Spinner, StatusPill, Token } from "@/components/ui";
import { api, ApiError, post, put } from "@/lib/api";
import { dayLabel, time12 } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Appointment, Prescription } from "@/lib/types";

type Med = Prescription["medicines"][number];
const EMPTY_MED: Med = { name: "", dosage: "", frequency: "", duration: "", notes: "" };
const FREQ = ["1-0-1", "1-0-0", "0-0-1", "1-1-1", "SOS", "Night"];

export default function Consult() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const toast = useToast();
  const { data: me } = useMe("doctor");
  const { data: a, isLoading } = useQuery({ queryKey: ["doctor-appt", id], queryFn: () => api<Appointment>(`/api/doctor/appointments/${id}`) });

  const [diagnosis, setDiagnosis] = useState("");
  const [meds, setMeds] = useState<Med[]>([{ ...EMPTY_MED }]);
  const [tests, setTests] = useState("");
  const [advice, setAdvice] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [preview, setPreview] = useState(false);

  // Fill the form once per visit, so autosave refreshes never overwrite what's being typed.
  const loaded = useRef<string | null>(null);
  useEffect(() => {
    if (!a || loaded.current === id) return;
    loaded.current = id;
    const rx = a.prescription;
    setDiagnosis(rx?.diagnosis ?? "");
    setMeds(rx?.medicines.length ? rx.medicines : [{ ...EMPTY_MED }]);
    setTests(rx?.tests.join(", ") ?? "");
    setAdvice(rx?.advice ?? "");
    setFollowUp(rx?.follow_up_date ?? "");
  }, [a, id]);

  const body = () => ({
    diagnosis, advice, medicines: meds.filter((m) => m.name.trim()),
    tests: tests.split(",").map((t) => t.trim()).filter(Boolean), follow_up_date: followUp || null,
  });
  const setRx = (rx: Prescription) => qc.setQueryData<Appointment>(["doctor-appt", id], (old) => (old ? { ...old, prescription: rx } : old));
  const autosave = useMutation({
    mutationFn: () => put<Prescription>(`/api/doctor/appointments/${id}/prescription`, body()),
    onSuccess: setRx,
  });
  const save = useMutation({
    mutationFn: async () => {
      await put<Prescription>(`/api/doctor/appointments/${id}/prescription`, body());
      return post<Prescription>(`/api/doctor/appointments/${id}/prescription/share`);
    },
    onSuccess: (rx) => { setRx(rx); toast(rx.version && rx.version > 1 ? `Updated prescription shared (version ${rx.version})` : "Prescription shared with the patient"); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't share", "err"),
  });
  // Autosave a draft 10 seconds after the last change.
  const snapshot = JSON.stringify(body());
  const lastSaved = useRef<string | null>(null);
  useEffect(() => {
    if (!a || loaded.current !== id) return;
    if (lastSaved.current === null) { lastSaved.current = snapshot; return; }
    if (snapshot === lastSaved.current) return;
    const t = setTimeout(() => { lastSaved.current = snapshot; autosave.mutate(); }, 10_000);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot]);
  const status = useMutation({
    mutationFn: (action: string) => post(`/api/doctor/appointments/${id}/status`, { action }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["doctor-appt", id] }); qc.invalidateQueries({ queryKey: ["doctor-queue"] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't update", "err"),
  });

  if (isLoading || !a) return <PageLoader />;
  const setMed = (i: number, patch: Partial<Med>) => setMeds((m) => m.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const draft: Prescription = { diagnosis, medicines: meds.filter((m) => m.name.trim()), tests: tests.split(",").map((t) => t.trim()).filter(Boolean), advice, follow_up_date: followUp || null, updated_at: null };
  const editable = !["cancelled", "no_show"].includes(a.status);

  return (
    <DoctorPage
      eyebrow={`${a.code} · ${dayLabel(a.visit_date)}${a.start_at ? ` · ${time12(a.start_at)}` : " · walk-in"}`}
      title={<span className="flex flex-wrap items-center gap-4">{a.patient.name} <StatusPill status={a.status} /></span>}
      actions={
        <div className="flex flex-wrap gap-2">
          {a.mode === "video" && ["confirmed", "checked_in", "in_consult"].includes(a.status) && (
            <JoinVideoButton path={`/api/doctor/appointments/${id}/video/join`} label={a.status === "in_consult" ? "Rejoin video" : a.patient_joined_video ? "Join video (patient waiting)" : "Join video"} title={`Consult with ${a.patient.name}`} className="btn btn-primary btn-sm" onJoined={() => qc.invalidateQueries({ queryKey: ["doctor-appt", id] })} />
          )}
          {a.status === "confirmed" && a.mode !== "video" && <button onClick={() => status.mutate("check_in")} className="btn btn-ghost btn-sm">Mark arrived</button>}
          {["confirmed", "checked_in"].includes(a.status) && <button onClick={() => status.mutate("start")} className="btn btn-ink btn-sm">Start consult</button>}
          {["in_consult", "checked_in", "confirmed"].includes(a.status) && <button onClick={() => status.mutate("complete")} className="btn btn-primary btn-sm"><Check className="size-4" /> Complete visit</button>}
        </div>
      }
    >
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <div className="space-y-5">
          <div className="flex rounded-full border border-line bg-white p-1 sm:w-fit">
            {["Write", "Preview"].map((t, i) => (
              <button key={t} onClick={() => setPreview(i === 1)} className={cx("flex-1 rounded-full px-5 py-2 text-sm font-bold", preview === (i === 1) ? "bg-ink text-white" : "text-ink-2")}>{t}</button>
            ))}
          </div>

          {preview ? (
            <div>
              <PrescriptionSheet a={a} rx={draft} doctorName={me?.full_name ?? ""} />
              <button onClick={() => window.print()} className="btn btn-ghost btn-sm mt-3"><Printer className="size-4" /> Print</button>
            </div>
          ) : (
            <div className="space-y-5 rounded-2xl border border-line bg-white p-6">
              {a.reason && <div className="rounded-2xl bg-mint-50 p-4 text-sm"><span className="eyebrow text-brand">Patient says</span><div className="mt-1 font-semibold">{a.reason}</div></div>}
              <label className="block">
                <span className="label">Diagnosis</span>
                <input disabled={!editable} value={diagnosis} onChange={(e) => setDiagnosis(e.target.value)} className="field display text-lg font-bold" placeholder="e.g. Contact dermatitis" />
              </label>

              <div>
                <div className="label">Medicines</div>
                <div className="space-y-2">
                  {meds.map((m, i) => (
                    <div key={i} className="grid gap-2 rounded-2xl bg-mint-50 p-3 sm:grid-cols-[1.5fr_0.8fr_1fr_0.8fr_auto]">
                      <input disabled={!editable} value={m.name} onChange={(e) => setMed(i, { name: e.target.value })} placeholder="Medicine & strength" className="field h-10" />
                      <input disabled={!editable} value={m.dosage} onChange={(e) => setMed(i, { dosage: e.target.value })} placeholder="Dose" className="field h-10" />
                      <div className="relative">
                        <input disabled={!editable} list={`freq-${i}`} value={m.frequency} onChange={(e) => setMed(i, { frequency: e.target.value })} placeholder="1-0-1" className="field num h-10" />
                        <datalist id={`freq-${i}`}>{FREQ.map((f) => <option key={f} value={f} />)}</datalist>
                      </div>
                      <input disabled={!editable} value={m.duration} onChange={(e) => setMed(i, { duration: e.target.value })} placeholder="5 days" className="field h-10" />
                      <button disabled={!editable} onClick={() => setMeds((x) => (x.length > 1 ? x.filter((_, j) => j !== i) : [{ ...EMPTY_MED }]))} className="grid size-10 place-items-center rounded-xl text-ink-3 hover:bg-white hover:text-danger" aria-label="Remove"><Trash2 className="size-4" /></button>
                    </div>
                  ))}
                </div>
                {editable && <button onClick={() => setMeds((m) => [...m, { ...EMPTY_MED }])} className="btn btn-ghost btn-sm mt-2"><Plus className="size-4" /> Add medicine</button>}
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block"><span className="label">Tests (comma separated)</span><input disabled={!editable} value={tests} onChange={(e) => setTests(e.target.value)} className="field" placeholder="CBC, Vitamin D" /></label>
                <label className="block"><span className="label">Follow-up</span><input disabled={!editable} type="date" value={followUp} onChange={(e) => setFollowUp(e.target.value)} className="field" /></label>
              </div>
              <label className="block"><span className="label">Advice</span><textarea disabled={!editable} value={advice} onChange={(e) => setAdvice(e.target.value)} rows={3} className="field" placeholder="Diet, care, when to come back" /></label>

              {editable && (
                <div className="flex items-center justify-between gap-3 border-t border-line pt-5">
                  <span className="text-xs text-ink-3">
                    {autosave.isPending ? "Saving draft…" : a.prescription?.status === "final"
                      ? `Shared with patient · version ${a.prescription.version}`
                      : a.prescription?.version
                        ? `Draft, edited since version ${a.prescription.version}. The patient still sees version ${a.prescription.version}.`
                        : a.prescription?.updated_at ? `Draft saved ${time12(a.prescription.updated_at)} · only you can see it` : "Drafts save automatically"}
                  </span>
                  <button onClick={() => save.mutate()} disabled={save.isPending || a.prescription?.status === "final" && snapshot === lastSaved.current} className="btn btn-primary btn-pop">{save.isPending ? <Spinner className="text-white" /> : a.prescription?.version ? "Share updated version" : "Save & share with patient"}</button>
                </div>
              )}
            </div>
          )}
        </div>

        <aside className="space-y-4">
          <div className="ticket p-5 [--cut:50%]">
            <div className="flex items-center justify-between">
              <div>
                <div className="eyebrow text-ink-3">Token</div>
                <Token n={a.token_no} className="display text-6xl leading-none" />
              </div>
              <div className="text-right text-sm">
                <div className="font-bold">{a.mode === "video" ? "Video" : a.clinic?.name}</div>
                <div className="text-ink-3">{a.source === "walk_in" ? "Walk-in" : "Booked online"}</div>
              </div>
            </div>
          </div>
          <div className="rounded-xl border border-line bg-white p-5">
            <div className="eyebrow text-ink-3">History with you</div>
            {a.history?.length ? (
              <ol className="mt-3 space-y-3">
                {a.history.map((h) => (
                  <li key={h.id}>
                    <Link href={`/doctor/appointments/${h.id}`} className="block rounded-2xl bg-mint-50 p-3 hover:bg-mint-100">
                      <div className="text-sm font-bold">{dayLabel(h.visit_date)}</div>
                      <div className="text-xs text-ink-2">{h.prescription?.diagnosis || h.reason || "No notes"}</div>
                    </Link>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="mt-2 text-sm text-ink-3">First visit with you.</p>
            )}
          </div>
          <Link href="/doctor" className="btn btn-ghost w-full">← Back to queue</Link>
        </aside>
      </div>
    </DoctorPage>
  );
}
