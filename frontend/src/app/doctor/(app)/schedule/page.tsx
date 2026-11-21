"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Building2, CalendarOff, Copy, Plus, Trash2, Video, X } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { useToast } from "@/components/providers";
import { cx, PageLoader, Spinner } from "@/components/ui";
import { api, ApiError, del, post, put } from "@/lib/api";
import { dayLabel, rupees, time12, WEEKDAYS_MON } from "@/lib/format";
import type { Doctor, Practice, Rule } from "@/lib/types";

type Sched = { practice: Practice; rules: Rule[]; blocks: { id: number; start_at: string; end_at: string; reason: string }[] };

export default function Schedule() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: me } = useQuery({ queryKey: ["doctor-me"], queryFn: () => api<Doctor & { practices: Practice[] }>("/api/doctor/me") });
  const [pid, setPid] = useState<number | null>(null);
  useEffect(() => { if (me && pid === null && me.practices[0]) setPid(me.practices[0].id); }, [me, pid]);

  const { data: s } = useQuery({ queryKey: ["schedule", pid], queryFn: () => api<Sched>(`/api/doctor/practices/${pid}/schedule`), enabled: !!pid });
  const [rules, setRules] = useState<Rule[]>([]);
  const [slot, setSlot] = useState(15);
  const [fee, setFee] = useState(0);
  useEffect(() => { if (s) { setRules(s.rules); setSlot(s.practice.slot_minutes); setFee(s.practice.fee); } }, [s]);

  const onErr = (e: unknown) => toast(e instanceof ApiError ? e.message : "Couldn't save", "err");
  const save = useMutation({
    mutationFn: () => put<Sched>(`/api/doctor/practices/${pid}/schedule`, { rules, slot_minutes: slot, fee }),
    onSuccess: (r) => { qc.setQueryData(["schedule", pid], r); qc.invalidateQueries({ queryKey: ["doctor-me"] }); toast("Schedule saved. New slots are live."); },
    onError: onErr,
  });
  const addBlock = useMutation({
    mutationFn: (b: object) => post<Sched>(`/api/doctor/practices/${pid}/blocks`, b),
    onSuccess: (r) => { qc.setQueryData(["schedule", pid], r); toast("Leave added. Those slots are hidden."); },
    onError: onErr,
  });
  const rmBlock = useMutation({ mutationFn: (id: number) => del<Sched>(`/api/doctor/practices/${pid}/blocks/${id}`), onSuccess: (r) => qc.setQueryData(["schedule", pid], r) });
  const addVideo = useMutation({
    mutationFn: (f: number) => post<{ id: number }>("/api/doctor/practices/video", { fee: f, slot_minutes: 15 }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["doctor-me"] }); setPid(r.id); toast("Video consults added. Now set your hours."); },
    onError: onErr,
  });

  if (!me) return <PageLoader />;
  const hasVideo = me.practices.some((p) => p.mode === "video");
  const byDay = (d: number) => rules.map((r, i) => ({ r, i })).filter((x) => x.r.weekday === d);
  const update = (i: number, patch: Partial<Rule>) => setRules((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const slotsPerWeek = rules.reduce((n, r) => {
    const [sh, sm] = r.start_time.split(":").map(Number);
    const [eh, em] = r.end_time.split(":").map(Number);
    return n + Math.max(0, Math.floor((eh * 60 + em - sh * 60 - sm) / slot));
  }, 0);
  const dirty = s && (JSON.stringify(rules) !== JSON.stringify(s.rules) || slot !== s.practice.slot_minutes || fee !== s.practice.fee);

  return (
    <DoctorPage
      title="Schedule"
      eyebrow="When patients can book you"
      actions={
        <div className="flex flex-wrap gap-2">
          {me.practices.map((p) => (
            <button key={p.id} onClick={() => setPid(p.id)} className={cx("flex items-center gap-2 rounded-full border px-4 py-2 text-sm font-bold", p.id === pid ? "border-line bg-ink text-white" : "border-line bg-white text-ink-2")}>
              {p.mode === "video" ? <Video className="size-4" /> : <Building2 className="size-4" />}
              {p.mode === "video" ? "Video" : p.clinic?.name}
            </button>
          ))}
        </div>
      }
    >
      {!s ? (
        me.practices.length ? <PageLoader /> : null
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1fr_340px]">
          <div className="rounded-2xl border border-line bg-white p-5 sm:p-6">
            <div className="grid gap-3 md:grid-cols-7">
              {WEEKDAYS_MON.map((label, d) => (
                <div key={label} className="rounded-2xl bg-mint-50 p-2.5">
                  <div className="mb-2 flex items-center justify-between px-1">
                    <span className="display text-lg font-bold">{label}</span>
                    {d > 0 && byDay(d - 1).length > 0 && (
                      <button title="Copy previous day" onClick={() => setRules((rs) => [...rs.filter((r) => r.weekday !== d), ...rs.filter((r) => r.weekday === d - 1).map((r) => ({ ...r, weekday: d }))])} className="text-ink-3 hover:text-brand"><Copy className="size-3.5" /></button>
                    )}
                  </div>
                  <div className="space-y-2">
                    {byDay(d).map(({ r, i }) => (
                      <div key={i} className="rounded-xl bg-white p-2 ring-1 ring-line">
                        <input type="time" value={r.start_time} onChange={(e) => update(i, { start_time: e.target.value })} className="num w-full rounded-md px-1 py-0.5 text-sm font-semibold outline-none focus:bg-mint-50" />
                        <input type="time" value={r.end_time} onChange={(e) => update(i, { end_time: e.target.value })} className="num w-full rounded-md px-1 py-0.5 text-sm font-semibold text-ink-3 outline-none focus:bg-mint-50" />
                        <button onClick={() => setRules((rs) => rs.filter((_, j) => j !== i))} className="mt-1 flex w-full items-center justify-center rounded-md py-0.5 text-ink-3 hover:bg-[#fef2f2] hover:text-danger" aria-label="Remove session"><X className="size-3.5" /></button>
                      </div>
                    ))}
                    <button onClick={() => setRules((rs) => [...rs, { weekday: d, start_time: byDay(d).length ? "17:00" : "10:00", end_time: byDay(d).length ? "20:00" : "13:00" }])} className="flex w-full items-center justify-center gap-1 rounded-xl border border-dashed border-mint-300 py-2 text-xs font-bold text-brand hover:border-brand hover:bg-white">
                      <Plus className="size-3.5" /> Session
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-4">
            <div className="rounded-2xl bg-brand-900 p-6 text-white">
              <div className="eyebrow text-lime">This week</div>
              <div className="display mt-2 text-4xl font-extrabold">{slotsPerWeek}</div>
              <div className="text-white/60">bookable slots</div>
              <div className="mt-6 grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="eyebrow text-white/50">Slot length</span>
                  <select value={slot} onChange={(e) => setSlot(Number(e.target.value))} className="mt-1 h-11 w-full rounded-xl bg-white/10 px-3 font-semibold outline-none">
                    {[10, 15, 20, 30, 45, 60].map((m) => <option key={m} value={m} className="text-ink">{m} min</option>)}
                  </select>
                </label>
                <label className="block">
                  <span className="eyebrow text-white/50">Fee (₹)</span>
                  <input type="number" min={0} value={fee} onChange={(e) => setFee(Number(e.target.value))} className="num mt-1 h-11 w-full rounded-xl bg-white/10 px-3 font-semibold outline-none" />
                </label>
              </div>
              <button disabled={!dirty || save.isPending} onClick={() => save.mutate()} className="btn btn-lime mt-5 h-12 w-full">
                {save.isPending ? <Spinner className="text-brand-900" /> : dirty ? "Save schedule" : "All changes saved"}
              </button>
            </div>

            <div className="rounded-2xl border border-line bg-white p-5">
              <div className="flex items-center gap-2"><CalendarOff className="size-4 text-brand" /><span className="font-bold">Leave & blocks</span></div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
                  addBlock.mutate({ start_at: `${f.date}T${f.from}:00`, end_at: `${f.date_to || f.date}T${f.to}:00`, reason: f.reason });
                  e.currentTarget.reset();
                }}
                className="mt-3 grid grid-cols-2 gap-2"
              >
                <input name="date" type="date" required className="field h-10 col-span-2" />
                <input name="from" type="time" required defaultValue="00:00" className="field num h-10" />
                <input name="to" type="time" required defaultValue="23:59" className="field num h-10" />
                <input name="reason" placeholder="Reason (private)" className="field col-span-2 h-10" />
                <button className="btn btn-ghost btn-sm col-span-2">Block time</button>
              </form>
              <ul className="mt-3 space-y-1.5">
                {s.blocks.map((b) => (
                  <li key={b.id} className="flex items-center justify-between rounded-xl bg-mint-50 px-3 py-2 text-sm">
                    <span><b>{dayLabel(b.start_at)}</b> <span className="num text-ink-3">{time12(b.start_at)}–{time12(b.end_at)}</span> {b.reason && <span className="text-ink-3">· {b.reason}</span>}</span>
                    <button onClick={() => rmBlock.mutate(b.id)} className="text-ink-3 hover:text-danger" aria-label="Remove"><Trash2 className="size-4" /></button>
                  </li>
                ))}
              </ul>
            </div>

            {!hasVideo && (
              <div className="rounded-2xl border border-dashed border-brand p-5">
                <div className="flex items-center gap-2 font-bold"><Video className="size-4 text-brand" /> Offer video consults</div>
                <p className="mt-1 text-sm text-ink-3">Same patients, from home. Follow-ups are the easy win.</p>
                <form onSubmit={(e) => { e.preventDefault(); addVideo.mutate(Number(new FormData(e.currentTarget).get("fee"))); }} className="mt-3 flex gap-2">
                  <input name="fee" type="number" min={0} required placeholder="Fee ₹" className="field num h-10" />
                  <button className="btn btn-primary btn-sm">Add</button>
                </form>
              </div>
            )}
            <p className="px-2 text-xs text-ink-3">Current fee {rupees(s.practice.fee)} · existing bookings are never moved by schedule changes.</p>
          </div>
        </div>
      )}
    </DoctorPage>
  );
}
