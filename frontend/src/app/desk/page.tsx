"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Building2, Clock3, LogOut, Megaphone, Plus, Undo2, UserCheck, UserX, XCircle } from "lucide-react";
import { useToast } from "@/components/providers";
import { cx, Empty, Logo, PageLoader, Spinner, StatusPill, Token, useNow } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { dayLabel, localDate, time12, todayIso } from "@/lib/format";
import { useLogout, useMe } from "@/lib/session";
import type { Practice, Queue } from "@/lib/types";

type DeskDoctor = { id: number; name: string; specialty: string | null; practices: Practice[] };
type DeskMe = { doctors: DeskDoctor[] };
type DeskQueue = { doctor_id: number; practices: Practice[]; practice: Practice | null; queue: Queue | null };

const DELAYS = [10, 15, 20, 30, 45, 60];

/**
 * The front desk (product review 4.1): today's line for the doctors this receptionist
 * works for. Arrivals, walk-ins, no-shows, cancellations and a running-late notice.
 * Calling patients in, prescriptions and closing the day stay with the doctor.
 */
export default function Desk() {
  const { data: user } = useMe("desk", { required: true });
  const logout = useLogout("desk");
  const qc = useQueryClient();
  const toast = useToast();
  const now = useNow(15_000);
  const [doctorId, setDoctorId] = useState<number | null>(null);
  const [practiceId, setPracticeId] = useState<number | null>(null);
  const [walkOpen, setWalkOpen] = useState(false);
  const [lateOpen, setLateOpen] = useState(false);
  const [minutes, setMinutes] = useState(20);

  const me = useQuery({ queryKey: ["desk-me"], queryFn: () => api<DeskMe>("/api/desk/me"), enabled: !!user });
  useEffect(() => {
    if (me.data && doctorId === null && me.data.doctors[0]) setDoctorId(me.data.doctors[0].id);
  }, [me.data, doctorId]);

  const key = ["desk-queue", doctorId, practiceId];
  const board = useQuery({
    queryKey: key,
    queryFn: () => api<DeskQueue>(`/api/desk/queue?doctor_id=${doctorId}${practiceId ? `&practice_id=${practiceId}` : ""}`),
    enabled: doctorId !== null,
    refetchInterval: 10_000,
  });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body: object }) => post<DeskQueue>(path, body),
    onSuccess: (r) => qc.setQueryData(key, r),
    onError: (e) => toast(e instanceof ApiError ? e.message : "Something went wrong", "err"),
  });

  if (!user || me.isLoading) return <PageLoader />;
  const doctors = me.data?.doctors ?? [];
  const doctor = doctors.find((d) => d.id === doctorId);
  const pid = board.data?.practice?.id;
  const q = board.data?.queue;
  const live = (iso: string | null) => !!iso && localDate(iso).getTime() > now.getTime();
  const mark = (id: number, action: string) => act.mutate({ path: `/api/desk/appointments/${id}/status`, body: { action } });

  return (
    <div className="min-h-dvh bg-mint-50/40">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-4 sm:px-8">
          <div className="flex items-center gap-4">
            <Logo href="/desk" />
            <span className="eyebrow hidden rounded-full bg-mint-100 px-2.5 py-1 text-brand-800 sm:inline">Front desk</span>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <span className="hidden font-semibold sm:inline">{user.full_name}</span>
            <button onClick={logout} className="btn btn-ghost btn-sm"><LogOut className="size-4" /> Sign out</button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
        {me.error ? (
          <Empty title="The front desk isn't available" body={me.error instanceof ApiError ? me.error.message : "Please try again in a minute."} />
        ) : !doctors.length ? (
          <Empty title="No desk to run yet" body="A doctor adds you from their Front desk page. If they removed you, ask them to invite you again." />
        ) : (
          <>
            <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
              <div>
                <div className="eyebrow text-brand">{dayLabel(todayIso(), { relative: false })}</div>
                <h1 className="display mt-1.5 text-4xl font-extrabold">{doctor?.name ?? "Today's line"}</h1>
                {doctor?.specialty && <div className="text-sm text-ink-3">{doctor.specialty}</div>}
              </div>
              <div className="flex flex-wrap gap-2">
                {doctors.length > 1 && (
                  <select value={doctorId ?? ""} onChange={(e) => { setDoctorId(Number(e.target.value)); setPracticeId(null); }} className="field h-10 w-auto" aria-label="Doctor">
                    {doctors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                )}
                {(board.data?.practices.length ?? 0) > 1 && (
                  <div className="flex rounded-full border border-line bg-white p-1">
                    {board.data!.practices.map((p) => (
                      <button key={p.id} onClick={() => setPracticeId(p.id)} className={cx("flex items-center gap-2 rounded-full px-4 py-2 text-sm font-bold", p.id === pid ? "bg-ink text-white" : "text-ink-2")}>
                        <Building2 className="size-4" /> {p.clinic?.name}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {board.isLoading ? (
              <PageLoader />
            ) : !q || !pid ? (
              <Empty title="No clinic line for this doctor" body="The desk covers in-clinic visits. This doctor has no active clinic yet." />
            ) : (
              <>
                <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {[
                    ["Waiting", q.waiting.length],
                    ["Now with doctor", q.now_serving ? `#${q.now_serving.token_no}` : "No one"],
                    ["Seen today", q.done_count],
                    ["Running late", q.delay_minutes ? `${q.delay_minutes}m` : "On time"],
                  ].map(([l, v]) => (
                    <div key={l} className="rounded-2xl border border-line bg-white px-4 py-3.5">
                      <div className="eyebrow text-ink-3">{l}</div>
                      <div className="num mt-1 text-xl font-bold">{v}</div>
                    </div>
                  ))}
                </div>

                {q.closed ? (
                  <div className="mb-6 rounded-2xl bg-[#fef2f2] px-5 py-4 font-semibold text-danger">Clinic closed for today. {q.notice}</div>
                ) : (
                  <div className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3">
                    <Megaphone className="size-5 text-brand" />
                    {q.notice ? (
                      <>
                        <span className="font-semibold">Live notice: <span className="text-brand-700">{q.notice}</span></span>
                        <button onClick={() => act.mutate({ path: "/api/desk/queue/announce", body: { doctor_id: doctorId, practice_id: pid, kind: "clear" } }, { onSuccess: () => toast("Notice cleared. Patients have been told.") })} className="btn btn-primary btn-sm ml-auto">Doctor is back</button>
                      </>
                    ) : lateOpen ? (
                      <div className="flex flex-1 flex-wrap items-center gap-2">
                        <span className="text-sm text-ink-2">Doctor running late by</span>
                        {DELAYS.map((m) => (
                          <button key={m} onClick={() => setMinutes(m)} className={cx("num rounded-full px-3 py-1.5 text-sm font-bold", minutes === m ? "bg-ink text-lime" : "bg-mint-50 text-ink-2")}>{m}m</button>
                        ))}
                        <button
                          disabled={act.isPending}
                          onClick={() => act.mutate({ path: "/api/desk/queue/announce", body: { doctor_id: doctorId, practice_id: pid, kind: "delay", minutes } }, { onSuccess: () => { setLateOpen(false); toast("Everyone in line got their new time"); } })}
                          className="btn btn-primary btn-sm ml-auto"
                        >Tell {q.waiting.length} patients</button>
                        <button onClick={() => setLateOpen(false)} className="btn btn-ghost btn-sm">Cancel</button>
                      </div>
                    ) : (
                      <>
                        <span className="text-sm text-ink-2">Tell everyone in line at once</span>
                        <button onClick={() => setLateOpen(true)} className="btn btn-ghost btn-sm ml-auto"><Clock3 className="size-4" /> Running late</button>
                      </>
                    )}
                  </div>
                )}

                <section className="rounded-2xl border border-line bg-white p-5 sm:p-6">
                  <div className="mb-4 flex items-center justify-between">
                    <h2 className="display text-2xl font-bold">Today&apos;s line <span className="num text-ink-3">{q.waiting.length}</span></h2>
                    {!q.closed && <button onClick={() => setWalkOpen((v) => !v)} className="btn btn-primary btn-sm"><Plus className="size-4" /> Walk-in</button>}
                  </div>

                  {walkOpen && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
                        act.mutate(
                          { path: "/api/desk/walk-ins", body: { doctor_id: doctorId, practice_id: pid, name: f.name, phone: f.phone || null, reason: f.reason } },
                          { onSuccess: () => { setWalkOpen(false); toast(`${f.name} added to the line`); } },
                        );
                      }}
                      className="mb-4 grid animate-rise gap-2 rounded-2xl bg-mint-50 p-3 sm:grid-cols-[1fr_1fr_1fr_auto]"
                    >
                      <input name="name" required minLength={2} maxLength={120} placeholder="Patient name" className="field h-10" autoFocus />
                      <input name="phone" type="tel" maxLength={20} placeholder="Mobile (optional)" className="field h-10" />
                      <input name="reason" maxLength={300} placeholder="Reason (optional)" className="field h-10" />
                      <button disabled={act.isPending} className="btn btn-primary h-10">{act.isPending ? <Spinner className="text-white" /> : "Add"}</button>
                    </form>
                  )}

                  {q.waiting.length === 0 ? (
                    <div className="rounded-2xl bg-mint-50 px-6 py-12 text-center text-ink-3">The line is empty.</div>
                  ) : (
                    <ol className="space-y-2">
                      {q.waiting.map((w) => {
                        const early = !q.started || live(w.no_show_from);
                        return (
                          <li key={w.id} className="grid grid-cols-[auto_1fr] items-center gap-4 rounded-2xl border border-line p-3 sm:grid-cols-[auto_1fr_auto]">
                            <div className="grid size-14 place-items-center rounded-xl bg-mint-100 text-brand-800"><Token n={w.token_no} className="text-xl" /></div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="truncate font-bold">{w.name}</span>
                                {w.source === "walk_in" && <span className="eyebrow rounded bg-ink px-1.5 py-0.5 !text-[9px] text-white">Walk-in</span>}
                                {w.status === "checked_in" && <span className="eyebrow !text-[9px] text-brand">● here</span>}
                              </div>
                              <div className="truncate text-xs text-ink-3">
                                {w.start_at ? `Slot ${time12(w.start_at)}` : "No slot"} · ETA <b className="num text-ink-2">{time12(w.eta)}</b>{w.reason ? ` · ${w.reason}` : ""}
                              </div>
                            </div>
                            <div className="col-span-2 flex flex-wrap justify-end gap-1 sm:col-span-1">
                              {w.status === "confirmed" && (
                                <button onClick={() => mark(w.id, "check_in")} className="btn btn-primary btn-sm"><UserCheck className="size-4" /> Arrived</button>
                              )}
                              {w.status === "checked_in" && live(w.undo_until) && (
                                <button onClick={() => mark(w.id, "undo")} className="btn btn-ghost btn-sm text-ink-3"><Undo2 className="size-4" /> Undo</button>
                              )}
                              <button
                                title={!q.started ? "Once the doctor starts the session" : early ? `No-show from ${time12(w.no_show_from)}` : "Didn't come"}
                                disabled={early}
                                onClick={() => mark(w.id, "no_show")}
                                className="btn btn-ghost btn-sm disabled:opacity-30"
                              ><UserX className="size-4" /> No-show</button>
                              <button
                                onClick={() => window.confirm(`Cancel ${w.name}'s visit? They'll be told and can rebook.`) && mark(w.id, "cancel")}
                                className="btn btn-ghost btn-sm text-danger"
                              ><XCircle className="size-4" /> Cancel</button>
                            </div>
                          </li>
                        );
                      })}
                    </ol>
                  )}
                  {q.undoable.filter((u) => live(u.undo_until)).map((u) => (
                    <div key={u.id} className="mt-3 flex items-center gap-3 rounded-2xl border border-dashed border-line px-4 py-2.5 text-sm">
                      <UserX className="size-4 text-ink-3" />
                      <span className="text-ink-2"><Token n={u.token_no} /> {u.name} marked no-show</span>
                      <button onClick={() => mark(u.id, "undo")} className="btn btn-ghost btn-sm ml-auto"><Undo2 className="size-4" /> Undo</button>
                    </div>
                  ))}
                  <p className="mt-4 text-xs text-ink-3">The doctor calls patients in from their screen. No-show unlocks 15 minutes after a patient&apos;s slot, once the session has started. Arrived and no-show can be undone for 5 minutes.</p>
                </section>
                <div className="mt-4 text-right text-xs text-ink-3"><StatusPill status="in_consult" label="auto-refresh 10s" /></div>
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
