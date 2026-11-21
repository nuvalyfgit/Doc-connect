"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Ban, Building2, Clock3, FileText, Megaphone, Play, Plus, Square, Undo2, UserCheck, UserX, Video } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { JoinVideoButton } from "@/components/video-call";
import { useToast } from "@/components/providers";
import { cx, Empty, FlapNumber, Modal, PageLoader, Spinner, StatusPill, Token, useNow } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { dayLabel, localDate, time12, todayIso } from "@/lib/format";
import type { Practice, Queue } from "@/lib/types";

type QueueResp = { practices: Practice[]; practice?: Practice; queue: Queue | null; no_one_arrived?: boolean };

function Elapsed({ since }: { since: string | null }) {
  const now = useNow(1000);
  if (!since) return null;
  const s = Math.max(0, Math.floor((now.getTime() - localDate(since).getTime()) / 1000));
  return <span className="num">{String(Math.floor(s / 60)).padStart(2, "0")}:{String(s % 60).padStart(2, "0")}</span>;
}

export default function QueueBoard() {
  const qc = useQueryClient();
  const toast = useToast();
  const [practiceId, setPracticeId] = useState<number | null>(null);
  const [walkOpen, setWalkOpen] = useState(false);
  const now = useNow(15_000);

  const key = ["doctor-queue", practiceId];
  const { data, isLoading } = useQuery({
    queryKey: key,
    queryFn: () => api<QueueResp>(`/api/doctor/queue${practiceId ? `?practice_id=${practiceId}` : ""}`),
    refetchInterval: 10_000,
  });
  const pid = data?.practice?.id;
  const q = data?.queue;

  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body: object }) => post<QueueResp | unknown>(path, body),
    onSuccess: (res) => {
      if (res && typeof res === "object" && "queue" in res) {
        qc.setQueryData(key, res);
        if ((res as QueueResp).no_one_arrived) toast("No one has arrived yet. Pick a patient from the line to call them in.");
      } else qc.invalidateQueries({ queryKey: ["doctor-queue"] });
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Something went wrong", "err"),
  });

  if (isLoading) return <PageLoader />;
  if (!data?.practices.length || !q || !pid)
    return (
      <DoctorPage title="Live queue">
        <Empty title="No practice set up yet" body="Ask your clinic admin to add you to a clinic, or add video consults from your schedule page." action={<Link href="/doctor/schedule" className="btn btn-primary">Open schedule</Link>} />
      </DoctorPage>
    );

  const call = (path: string, body: object = { practice_id: pid }) => act.mutate({ path, body });
  const serving = q.now_serving;
  // Call next takes the first patient who has actually arrived.
  const next = q.waiting.find((w) => w.status === "checked_in");
  const blocked = q.notice_active || q.closed;
  const mark = (id: number, action: string) => call(`/api/doctor/appointments/${id}/status`, { action });
  const live = (iso: string | null) => !!iso && localDate(iso).getTime() > now.getTime();

  return (
    <DoctorPage
      eyebrow={`${dayLabel(q.visit_date)} · ${dayLabel(todayIso(), { relative: false })}`}
      title="Live queue"
      actions={
        data.practices.length > 1 && (
          <div className="flex rounded-full border border-line bg-white p-1">
            {data.practices.map((p) => (
              <button key={p.id} onClick={() => setPracticeId(p.id)} className={cx("flex items-center gap-2 rounded-full px-4 py-2 text-sm font-bold", p.id === pid ? "bg-ink text-white" : "text-ink-2")}>
                {p.mode === "video" ? <Video className="size-4" /> : <Building2 className="size-4" />}
                {p.mode === "video" ? "Video" : p.clinic?.name}
              </button>
            ))}
          </div>
        )
      }
    >
      {/* stats strip */}
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-5">
        {[
          ["Waiting", q.waiting.length],
          ["Seen today", q.done_count],
          ["Avg consult", `${q.avg_consult_minutes}m`],
          ["Running late", q.delay_minutes ? `${q.delay_minutes}m` : "On time"],
          ["Session", q.started ? (q.ended ? "Ended" : `Since ${time12(q.started_at)}`) : "Not started"],
        ].map(([l, v]) => (
          <div key={l} className="rounded-2xl border border-line bg-white px-4 py-3.5">
            <div className="eyebrow text-ink-3">{l}</div>
            <div className={cx("num mt-1 text-xl font-bold", l === "Running late" && q.delay_minutes > 10 && "text-warn")}>{v}</div>
          </div>
        ))}
      </div>

      <Broadcast q={q} pid={pid} onDone={(res) => qc.setQueryData(key, res)} />

      <div className="grid gap-6 xl:grid-cols-[1.1fr_1fr]">
        {/* now serving */}
        <section className="relative overflow-hidden rounded-2xl bg-brand-900 p-7 text-white sm:p-9">
          <div className="dot-grid-dark absolute inset-0 opacity-60" />
          <div className="relative">
            <div className="flex items-center justify-between">
              <span className="eyebrow flex items-center gap-2 text-lime"><span className={cx("size-1.5 rounded-full bg-lime", serving && "animate-pulse")} /> Now serving</span>
              {serving && <span className="eyebrow text-white/50">In room <Elapsed since={serving.started_at} /></span>}
            </div>

            <div className="mt-6 flex flex-wrap items-end gap-6">
              <FlapNumber value={serving ? (serving.token_no >= 100 ? serving.token_no - 100 : serving.token_no) : null} className="text-[6.5rem] sm:text-[8.5rem]" />
              {serving && serving.token_no >= 100 && <span className="eyebrow mb-4 rounded-full bg-lime px-2 py-1 text-brand-900">Walk-in</span>}
            </div>
            {serving ? (
              <div className="mt-6">
                <div className="display text-4xl font-bold">{serving.name}</div>
                {serving.reason && <div className="mt-1 text-white/60">{serving.reason}</div>}
              </div>
            ) : (
              <div className="display mt-6 text-3xl font-bold text-white/50">{q.waiting.length ? "Room is free." : "No one waiting."}</div>
            )}

            <div className="mt-9 flex flex-wrap gap-3">
              {!q.started ? (
                <button onClick={() => call("/api/doctor/queue/start")} className="btn btn-lime h-14 px-7 text-base"><Play className="size-5" /> Start session</button>
              ) : (
                <button
                  disabled={act.isPending || blocked || (!serving && !next)}
                  onClick={() => call("/api/doctor/queue/next")}
                  className="btn btn-lime h-14 px-7 text-base"
                >
                  {act.isPending ? <Spinner className="text-brand-900" /> : serving ? (
                    next ? <>Done · call <Token n={next.token_no} /> <ArrowRight className="size-5" /></> : <>Done · no one here yet</>
                  ) : next ? <>Call <Token n={next.token_no} /> <ArrowRight className="size-5" /></> : <>No one has arrived</>}
                </button>
              )}
              {serving && data.practice?.mode === "video" && (
                <JoinVideoButton path={`/api/doctor/appointments/${serving.id}/video/join`} label="Join video" title={`Consult with ${serving.name}`} className="btn btn-lime h-14 px-6 text-base" />
              )}
              {serving && (
                <Link href={`/doctor/appointments/${serving.id}`} className="btn h-14 border border-white/20 px-6 text-base text-white hover:bg-white/10">
                  <FileText className="size-5" /> Notes & prescription
                </Link>
              )}
              {q.started && !q.ended && !serving && !q.closed && (
                <button onClick={() => call("/api/doctor/queue/end")} className="btn h-14 px-5 text-white/60 hover:text-white"><Square className="size-4" /> End session</button>
              )}
            </div>
            {q.started && q.notice_active && (
              <p className="mt-4 text-sm text-white/70">You&apos;ve posted a running-late notice. Tap <b>I&apos;m back</b> above to start calling patients again.</p>
            )}
            {q.started && !blocked && !serving && !next && q.waiting.length > 0 && (
              <p className="mt-4 text-sm text-white/70">No one has checked in yet. You can still call a patient from the line with <b>Call in</b>.</p>
            )}
          </div>
        </section>

        {/* line */}
        <section className="rounded-2xl border border-line bg-white p-5 sm:p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="display text-2xl font-bold">Up next <span className="num text-ink-3">{q.waiting.length}</span></h2>
            {data.practice?.mode === "in_clinic" && (
              <button onClick={() => setWalkOpen((v) => !v)} className="btn btn-ghost btn-sm"><Plus className="size-4" /> Walk-in</button>
            )}
          </div>

          {walkOpen && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
                act.mutate({ path: "/api/doctor/walk-ins", body: { practice_id: pid, ...f } }, { onSuccess: () => { setWalkOpen(false); toast(`${f.name} added to the line`); } });
              }}
              className="mb-4 grid animate-rise gap-2 rounded-2xl bg-mint-50 p-3 sm:grid-cols-[1fr_1fr_auto]"
            >
              <input name="name" required minLength={2} placeholder="Patient name" className="field h-10" autoFocus />
              <input name="reason" placeholder="Reason (optional)" className="field h-10" />
              <button className="btn btn-primary h-10">Add</button>
            </form>
          )}

          {q.waiting.length === 0 ? (
            <div className="rounded-2xl bg-mint-50 px-6 py-12 text-center text-ink-3">The line is empty.</div>
          ) : (
            <ol className="space-y-2">
              {q.waiting.map((w, i) => (
                <li key={w.id} className={cx("group grid grid-cols-[auto_1fr_auto] items-center gap-4 rounded-2xl border p-3 transition", i === 0 ? "border-brand bg-mint-50" : "border-line")}>
                  <div className={cx("grid size-14 place-items-center rounded-xl", i === 0 ? "bg-brand text-white" : "bg-mint-100 text-brand-800")}>
                    <Token n={w.token_no} className="text-xl" />
                  </div>
                  <Link href={`/doctor/appointments/${w.id}`} className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="truncate font-bold">{w.name}</span>
                      {w.source === "walk_in" ? <span className="eyebrow rounded bg-ink px-1.5 py-0.5 !text-[9px] text-white">Walk-in</span> : null}
                      {w.status === "checked_in" && <span className="eyebrow !text-[9px] text-brand">● here</span>}
                    </div>
                    <div className="truncate text-xs text-ink-3">
                      {w.start_at ? `Slot ${time12(w.start_at)}` : "No slot"} · ETA <b className="num text-ink-2">{time12(w.eta)}</b>{w.reason ? ` · ${w.reason}` : ""}
                    </div>
                  </Link>
                  <div className="flex items-center gap-1">
                    {w.status === "checked_in" && live(w.undo_until) && (
                      <button title="Undo arrived (5 min)" onClick={() => mark(w.id, "undo")} className="btn btn-ghost btn-sm text-ink-3"><Undo2 className="size-4" /> Undo</button>
                    )}
                    {q.started && !serving && !blocked && (
                      <button title="Call this patient in now" onClick={() => call("/api/doctor/queue/next", { practice_id: pid, appointment_id: w.id })} className="btn btn-ghost btn-sm text-brand">Call in</button>
                    )}
                    <div className="flex gap-1 opacity-100 sm:opacity-0 sm:transition sm:group-hover:opacity-100">
                      {w.status === "confirmed" && (
                        <button title="Mark arrived" onClick={() => mark(w.id, "check_in")} className="grid size-9 place-items-center rounded-lg text-brand hover:bg-mint-100"><UserCheck className="size-4" /></button>
                      )}
                      {(() => {
                        const early = !q.started || live(w.no_show_from);
                        const title = !q.started ? "Start the session first" : early ? `No-show from ${time12(w.no_show_from)}` : "No-show";
                        return (
                          <button title={title} disabled={early} onClick={() => mark(w.id, "no_show")} className="grid size-9 place-items-center rounded-lg text-ink-3 hover:bg-[#fef2f2] hover:text-danger disabled:cursor-not-allowed disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-ink-3"><UserX className="size-4" /></button>
                        );
                      })()}
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}
          {q.undoable.filter((u) => live(u.undo_until)).map((u) => (
            <div key={u.id} className="mt-3 flex items-center gap-3 rounded-2xl border border-dashed border-line px-4 py-2.5 text-sm">
              <UserX className="size-4 text-ink-3" />
              <span className="text-ink-2"><Token n={u.token_no} /> {u.name} marked no-show</span>
              <button onClick={() => mark(u.id, "undo")} className="btn btn-ghost btn-sm ml-auto"><Undo2 className="size-4" /> Undo</button>
            </div>
          ))}
          <p className="mt-4 text-xs text-ink-3">No-show unlocks 15 minutes after a patient&apos;s slot. Arrived and no-show marks can be undone for 5 minutes. Patients see these ETAs live. They update every time you call the next patient.</p>
        </section>
      </div>
      <div className="mt-4 text-right text-xs text-ink-3"><StatusPill status="in_consult" label="auto-refresh 10s" /></div>
    </DoctorPage>
  );
}

const DELAYS = [10, 15, 20, 30, 45, 60];

/** Tell everyone in today's line at once: running late, or closed for the day. */
function Broadcast({ q, pid, onDone }: { q: Queue; pid: number; onDone: (r: QueueResp) => void }) {
  const toast = useToast();
  const [open, setOpen] = useState<"delay" | "closed" | null>(null);
  const [minutes, setMinutes] = useState(20);
  const [message, setMessage] = useState("");
  const [confirm, setConfirm] = useState("");
  const send = useMutation({
    mutationFn: (body: object) => post<QueueResp>("/api/doctor/queue/announce", { practice_id: pid, ...body }),
    onSuccess: (r, body) => {
      onDone(r);
      setOpen(null);
      setMessage("");
      setConfirm("");
      const kind = (body as { kind: string }).kind;
      toast(kind === "clear" ? "You're back. Patients have been told." : kind === "closed" ? "Clinic closed. Everyone in line has been told." : `Everyone in line got their new ETA`);
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't send", "err"),
  });
  const people = q.waiting.length;

  if (q.closed) {
    return <div className="mb-6 rounded-2xl bg-[#fef2f2] px-5 py-4 font-semibold text-danger">Clinic closed for today. {q.notice} <span className="font-normal text-ink-2">Only a portal admin can reopen it.</span></div>;
  }
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3">
        <Megaphone className="size-5 text-brand" />
        {q.notice ? (
          <>
            <span className="font-semibold">Live notice: <span className="text-brand-700">{q.notice}</span></span>
            <button onClick={() => send.mutate({ kind: "clear" })} className="btn btn-primary btn-sm ml-auto">{q.notice_active ? "I'm back" : "Clear notice"}</button>
          </>
        ) : (
          <>
            <span className="text-sm text-ink-2">Tell all <b className="num">{people}</b> people in line at once</span>
            <div className="ml-auto flex gap-2">
              <button onClick={() => setOpen("delay")} className="btn btn-ghost btn-sm"><Clock3 className="size-4" /> Running late</button>
              <button onClick={() => setOpen("closed")} className="btn btn-ghost btn-sm text-danger"><Ban className="size-4" /> Close today</button>
            </div>
          </>
        )}
      </div>

      <Modal open={open === "delay"} onClose={() => setOpen(null)} title="How late are you running?">
        <div className="grid grid-cols-3 gap-2">
          {DELAYS.map((m) => (
            <button key={m} onClick={() => setMinutes(m)} className={cx("num h-14 rounded-2xl text-lg font-bold", minutes === m ? "bg-ink text-lime" : "bg-mint-50 text-ink-2 hover:bg-mint-100")}>{m} min</button>
          ))}
        </div>
        <input value={message} onChange={(e) => setMessage(e.target.value)} maxLength={200} placeholder="Optional note, e.g. emergency at the hospital" className="field mt-4" />
        <p className="mt-3 text-sm text-ink-3"><b className="num text-ink">{people}</b> patients get their new ETA right away. Nobody is called before you&apos;re back.</p>
        <div className="mt-5 flex justify-end gap-2">
          <button onClick={() => setOpen(null)} className="btn btn-ghost">Cancel</button>
          <button onClick={() => send.mutate({ kind: "delay", minutes, message })} disabled={send.isPending} className="btn btn-primary">{send.isPending ? <Spinner className="text-white" /> : `Send to ${people} patients`}</button>
        </div>
      </Modal>

      <Modal open={open === "closed"} onClose={() => setOpen(null)} title="Close the clinic for today?">
        <p className="text-ink-2">Use this only for a real closure. All <b className="num">{people}</b> waiting patients are cancelled and get a message with a one-tap link to rebook. Only a portal admin can reopen the day.</p>
        {q.now_serving ? (
          <p className="mt-4 rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">A patient is with you right now. Finish their consult before closing the day.</p>
        ) : (
          <>
            <input value={message} onChange={(e) => setMessage(e.target.value)} maxLength={200} placeholder="Reason patients will see, e.g. power cut (required)" className="field mt-4" />
            <label className="mt-3 block text-sm text-ink-2">Type <b>CLOSE</b> to confirm
              <input value={confirm} onChange={(e) => setConfirm(e.target.value)} maxLength={10} className="field mt-1.5" autoComplete="off" />
            </label>
          </>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <button onClick={() => setOpen(null)} className="btn btn-ghost">Keep open</button>
          <button
            onClick={() => send.mutate({ kind: "closed", message, confirm })}
            disabled={send.isPending || !!q.now_serving || message.trim().length < 3 || confirm.trim().toUpperCase() !== "CLOSE"}
            className="btn bg-danger text-white disabled:opacity-40"
          >{send.isPending ? <Spinner className="text-white" /> : "Close & notify"}</button>
        </div>
      </Modal>
    </>
  );
}
