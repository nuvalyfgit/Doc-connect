"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AlertTriangle, Building2, CalendarClock, DoorOpen, MapPin, PartyPopper, Printer, Video } from "lucide-react";
import { useToast } from "@/components/providers";
import { Avatar, cx, Modal, PageLoader, Spinner, StatusPill, Token, useNow } from "@/components/ui";
import { PrescriptionSheet } from "@/components/prescription-sheet";
import { JoinVideoButton } from "@/components/video-call";
import { api, ApiError, post } from "@/lib/api";
import { dayLabel, localDate, minutesUntil, rupees, time12 } from "@/lib/format";
import { haversineKm, travelMinutes } from "@/lib/geo";
import { useMe } from "@/lib/session";
import type { Appointment } from "@/lib/types";

const TRAVEL = [10, 20, 30, 45];

function Detail() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const toast = useToast();
  const qc = useQueryClient();
  const now = useNow(15_000);
  const { data: me } = useMe("patient", { required: true });
  const [travel, setTravel] = useState(20);
  const [cancelOpen, setCancelOpen] = useState(false);

  const { data: a, isLoading } = useQuery({
    queryKey: ["appointment", id],
    queryFn: () => api<Appointment>(`/api/patient/appointments/${id}`),
    enabled: !!me,
    // The live ticket polls; WebSockets replace this later.
    refetchInterval: (q) => (q.state.data?.live ? 15_000 : false),
  });

  const cancel = useMutation({
    mutationFn: () => post(`/api/patient/appointments/${id}/cancel`, {}),
    onSuccess: () => { toast("Appointment cancelled"); setCancelOpen(false); qc.invalidateQueries({ queryKey: ["appointment", id] }); qc.invalidateQueries({ queryKey: ["my-appointments"] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't cancel", "err"),
  });
  const checkIn = useMutation({
    mutationFn: () => post(`/api/patient/appointments/${id}/check-in`),
    onSuccess: () => { toast("Checked in. The doctor knows you're here."); qc.invalidateQueries({ queryKey: ["appointment", id] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't check in", "err"),
  });

  if (isLoading || !a) return <PageLoader />;

  const live = a.live;
  const etaMin = live?.eta ? minutesUntil(live.eta, now) : null;
  const leaveAt = live?.eta ? new Date(localDate(live.eta).getTime() - travel * 60000) : null;
  const leaveIn = leaveAt ? Math.round((leaveAt.getTime() - now.getTime()) / 60000) : null;
  const yourTurn = a.status === "in_consult";
  const isActive = ["confirmed", "checked_in", "in_consult"].includes(a.status);
  const dots = live ? Math.min(live.people_ahead, 8) : 0;

  return (
    <div className="mx-auto max-w-6xl px-4 pt-8 sm:px-6">
      <Link href="/appointments" className="text-sm font-semibold text-ink-3 hover:text-ink print:hidden">← Your visits</Link>

      {params.get("new") && isActive && (
        <div className="mt-5 flex animate-rise items-center gap-3 rounded-2xl bg-mint-100 px-5 py-4 text-brand-800 print:hidden">
          <PartyPopper className="size-5" />
          <span className="font-semibold">You&apos;re booked. Keep this page open on the day, it updates by itself.</span>
        </div>
      )}

      <div className="mt-6 grid gap-8 lg:grid-cols-[440px_1fr] print:block">
        {/* ------------------------------------------------ the ticket */}
        <div className="print:hidden">
          <div className={isActive ? "drop-shadow-[10px_10px_0_var(--color-brand)]" : "opacity-90"}>
          <div className="ticket [--cut:56%]">
            <div className="p-7">
              <div className="flex items-center justify-between">
                <span className="eyebrow text-ink-3">{a.code}</span>
                <StatusPill status={a.status} />
              </div>
              <div className="mt-4 flex items-end justify-between">
                <div>
                  <div className="eyebrow text-ink-3">Token</div>
                  <Token n={a.token_no} className="display text-[7.5rem] leading-[0.85]" />
                </div>
                {live?.now_serving_token != null && !yourTurn && (
                  <div className="mb-2 text-right">
                    <div className="eyebrow text-ink-3">Now serving</div>
                    <Token n={live.now_serving_token} className="text-4xl text-brand" />
                  </div>
                )}
              </div>
              <div className="mt-6 flex items-center gap-3">
                <Avatar name={a.doctor!.name} size={44} />
                <div>
                  <Link href={`/doctors/${a.doctor!.id}`} className="font-bold hover:text-brand">{a.doctor!.name}</Link>
                  <div className="text-sm text-ink-3">{a.doctor!.specialty}</div>
                </div>
              </div>
            </div>
            <div className="perf mx-7" />
            <div className="grid grid-cols-2 gap-4 p-7 text-sm">
              <div>
                <div className="eyebrow text-ink-3">When</div>
                <div className="mt-1 font-bold">{dayLabel(a.visit_date)}</div>
                <div className="num text-ink-2">{time12(a.start_at)}</div>
              </div>
              <div>
                <div className="eyebrow text-ink-3">Where</div>
                <div className="mt-1 flex items-center gap-1 font-bold">{a.mode === "video" ? <><Video className="size-4" /> Video</> : <><Building2 className="size-4" /> {a.clinic?.name}</>}</div>
                {a.clinic && <div className="text-ink-2">{a.clinic.locality}, {a.clinic.city}</div>}
              </div>
              <div>
                <div className="eyebrow text-ink-3">Patient</div>
                <div className="mt-1 font-bold">{a.patient.name}</div>
              </div>
              <div>
                <div className="eyebrow text-ink-3">Fee</div>
                <div className="num mt-1 font-bold">{rupees(a.fee)}</div>
                <div className="text-xs text-ink-3">Pay at the clinic</div>
              </div>
            </div>
          </div>
          </div>

          {a.can_check_in && (
            <button onClick={() => checkIn.mutate()} disabled={checkIn.isPending} className="btn btn-primary btn-pop mt-6 h-14 w-full text-base">
              {checkIn.isPending ? <Spinner className="text-white" /> : <><DoorOpen className="size-5" /> I&apos;m at the clinic, check me in</>}
            </button>
          )}
          {isActive && (
            <div className="mt-5 flex flex-wrap gap-2">
              {a.clinic && (
                <a className="btn btn-ghost btn-sm" target="_blank" rel="noreferrer" href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${a.clinic.name} ${a.clinic.address} ${a.clinic.locality} ${a.clinic.city}`)}`}>
                  <MapPin className="size-4" /> Directions
                </a>
              )}
              {a.status === "confirmed" && (
                <button onClick={() => setCancelOpen(true)} className="btn btn-ghost btn-sm text-danger">Cancel visit</button>
              )}
            </div>
          )}
        </div>

        {/* ------------------------------------------------ live / outcome panel */}
        <div className="space-y-6">
          {a.video && ["confirmed", "checked_in", "in_consult"].includes(a.status) && (
            <VideoPanel a={a} onCancel={() => cancel.mutate()} cancelling={cancel.isPending} />
          )}
          {yourTurn && (
            <div className="relative overflow-hidden rounded-2xl bg-brand p-8 text-white print:hidden">
              <div className="dot-grid-dark absolute inset-0" />
              <div className="relative">
                <div className="eyebrow text-lime">It&apos;s your turn</div>
                <div className="display mt-3 text-6xl font-extrabold">{a.mode === "video" ? "Join the call." : "Walk right in."}</div>
                <p className="mt-3 text-white/75">{a.doctor!.name} is ready for {a.patient.name}.</p>
              </div>
            </div>
          )}

          {live && !yourTurn && (
            <div className="rounded-2xl bg-brand-900 p-7 text-white print:hidden sm:p-9">
              <div className="flex items-center justify-between">
                <span className="eyebrow flex items-center gap-2 text-lime"><span className="size-1.5 animate-pulse rounded-full bg-lime" /> Live queue</span>
                <span className="eyebrow text-white/40">refreshes every 15s</span>
              </div>

              {live.notice ? (
                <div className="mt-5 flex items-start gap-3 rounded-xl bg-lime px-4 py-3 text-sm text-brand-900">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                  <span><b>Message from the doctor:</b> {live.notice}. Your ETA below already includes it.</span>
                </div>
              ) : live.delay_minutes >= 5 && (
                <div className="mt-5 flex items-center gap-2 rounded-xl bg-white/[0.07] px-4 py-3 text-sm">
                  <AlertTriangle className="size-4 text-lime" /> Doctor is running about <b className="num">{live.delay_minutes} min</b> behind. Your ETA already includes it.
                </div>
              )}

              <div className="mt-7 grid gap-8 sm:grid-cols-2">
                <div>
                  <div className="eyebrow text-white/50">Expected to be seen</div>
                  <div className="display mt-2 text-7xl font-extrabold text-lime">{time12(live.eta).replace(" ", "")}</div>
                  <div className="mt-1 text-white/70">
                    {etaMin === null ? "" : etaMin <= 1 ? "any minute now" : etaMin < 120 ? `in ${etaMin} min` : `${dayLabel(a.visit_date)}`}
                  </div>
                </div>
                <div>
                  <div className="eyebrow text-white/50">People ahead of you</div>
                  <div className="display mt-2 text-7xl font-extrabold">{live.people_ahead}</div>
                  <div className="mt-3 flex items-center gap-1.5">
                    {Array.from({ length: dots }).map((_, i) => <span key={i} className="size-3 rounded-full bg-white/30" />)}
                    <span className="size-3.5 rounded-full bg-lime ring-4 ring-lime/20" />
                    <span className="ml-1 text-xs text-white/50">you</span>
                  </div>
                </div>
              </div>

              {a.mode === "in_clinic" && leaveAt && (
                <div className="mt-8 rounded-2xl bg-white p-5 text-ink">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <CalendarClock className="size-6 text-brand" />
                      <div>
                        <div className="eyebrow text-ink-3">Leave home at</div>
                        <div className="display text-3xl font-bold">
                          {leaveAt.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}
                          {leaveIn !== null && leaveIn > 0 && leaveIn < 240 && <span className="ml-2 text-base font-semibold text-ink-3">in {leaveIn} min</span>}
                          {leaveIn !== null && leaveIn <= 0 && <span className="ml-2 text-base font-semibold text-brand">now</span>}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-1 rounded-full bg-mint-50 p-1">
                      <span className="px-2 text-xs font-semibold text-ink-3">I&apos;m</span>
                      {[...new Set([...TRAVEL, travel])].sort((x, y) => x - y).map((t) => (
                        <button key={t} onClick={() => setTravel(t)} className={cx("num rounded-full px-2.5 py-1 text-xs font-bold", travel === t ? "bg-ink text-white" : "text-ink-2")}>{t}m</button>
                      ))}
                      <span className="px-2 text-xs font-semibold text-ink-3">away</span>
                    </div>
                  </div>
                  {a.clinic?.latitude != null && a.clinic.longitude != null && (
                    <TravelEstimate clinic={{ lat: a.clinic.latitude, lng: a.clinic.longitude }} onEstimate={setTravel} />
                  )}
                </div>
              )}


              <div className="mt-6 text-xs text-white/40">
                ETA uses this doctor&apos;s real average consult time ({live.avg_consult_minutes} min) and everyone in line, including walk-ins.
              </div>
            </div>
          )}

          {a.prescription ? (
            <div>
              <div className="mb-3 flex items-center justify-between print:hidden">
                <h2 className="display text-3xl font-bold">Prescription</h2>
                <button onClick={() => window.print()} className="btn btn-ghost btn-sm"><Printer className="size-4" /> Print / save PDF</button>
              </div>
              <PrescriptionSheet a={a} rx={a.prescription} doctorName={a.doctor!.name} doctorTitle={a.doctor!.title} />
            </div>
          ) : a.status === "completed" ? (
            <div className="card p-6 text-ink-3">No prescription was written for this visit.</div>
          ) : null}

          {a.status === "completed" && <ReviewBox a={a} />}
          {(a.status === "cancelled" || a.status === "no_show") && (
            <div className="card p-6">
              <div className="display text-2xl font-bold">{a.status === "cancelled" ? "This visit was cancelled." : "Marked as a no-show."}</div>
              {a.cancel_reason && <p className="mt-1 text-ink-2">{a.cancel_reason}</p>}
              <Link href={`/doctors/${a.doctor!.id}`} className="btn btn-primary mt-4">Book again</Link>
            </div>
          )}
          {!live && isActive && !yourTurn && (
            <div className="card dot-grid p-7">
              <div className="display text-2xl font-bold">Live tracking starts on the day.</div>
              <p className="mt-2 text-ink-2">On {dayLabel(a.visit_date)} this page shows your place in line and when to leave home.</p>
            </div>
          )}
        </div>
      </div>

      <Modal open={cancelOpen} onClose={() => setCancelOpen(false)} title="Cancel this visit?">
        <p className="text-ink-2">Token {a.token_no} with {a.doctor!.name} on {dayLabel(a.visit_date)} at {time12(a.start_at)} goes back to other patients.</p>
        <div className="mt-6 flex justify-end gap-2">
          <button onClick={() => setCancelOpen(false)} className="btn btn-ghost">Keep it</button>
          <button onClick={() => cancel.mutate()} disabled={cancel.isPending} className="btn bg-danger text-white">{cancel.isPending ? <Spinner className="text-white" /> : "Cancel visit"}</button>
        </div>
      </Modal>
    </div>
  );
}

function ReviewBox({ a }: { a: Appointment }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const send = useMutation({
    mutationFn: () => post(`/api/patient/appointments/${a.id}/review`, { rating, comment }),
    onSuccess: () => { toast("Thanks, review posted"); qc.invalidateQueries({ queryKey: ["appointment", String(a.id)] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't post", "err"),
  });
  if (a.review) {
    return (
      <div className="card p-6 print:hidden">
        <div className="eyebrow text-ink-3">Your review</div>
        <div className="mt-2 display text-3xl font-bold">{"★".repeat(a.review.rating)}<span className="text-mint-200">{"★".repeat(5 - a.review.rating)}</span></div>
        {a.review.comment && <p className="mt-2 text-ink-2">{a.review.comment}</p>}
      </div>
    );
  }
  return (
    <div className="card p-6 print:hidden">
      <div className="display text-2xl font-bold">How was it?</div>
      <div className="mt-4 flex gap-1">
        {[1, 2, 3, 4, 5].map((i) => (
          <button key={i} onClick={() => setRating(i)} className={cx("display text-4xl transition hover:scale-110", i <= rating ? "text-brand" : "text-mint-200")} aria-label={`${i} stars`}>★</button>
        ))}
      </div>
      <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={3} maxLength={1000} placeholder="Did they start on time? Did they listen?" className="field mt-4" />
      <button disabled={!rating || send.isPending} onClick={() => send.mutate()} className="btn btn-primary mt-3">Post review</button>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Detail />
    </Suspense>
  );
}

/** Video consult: consent, then join from 10 minutes before the slot. Rejoin any time after a dropped call. */
function VideoPanel({ a, onCancel, cancelling }: { a: Appointment; onCancel: () => void; cancelling: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [agree, setAgree] = useState(false);
  const v = a.video!;
  const refresh = () => qc.invalidateQueries({ queryKey: ["appointment", String(a.id)] });
  const consent = useMutation({
    mutationFn: () => post(`/api/patient/appointments/${a.id}/video/consent`),
    onSuccess: refresh,
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't save", "err"),
  });
  return (
    <div className="rounded-2xl border border-line bg-white p-6 print:hidden">
      <div className="flex items-center gap-2"><Video className="size-5 text-brand" /><span className="display text-2xl font-bold">Video consult</span></div>
      {v.doctor_no_show ? (
        <div className="mt-4 rounded-xl bg-[#fffbeb] p-4 text-sm text-warn">
          <b>The doctor hasn&apos;t joined yet.</b> You can keep waiting, or cancel and book another time.
          <button onClick={onCancel} disabled={cancelling} className="btn btn-ghost btn-sm mt-3 text-danger">Cancel and rebook</button>
        </div>
      ) : null}
      {!v.consented ? (
        <div className="mt-4 space-y-3 text-sm text-ink-2">
          <p>Before your consult: video consults follow India&apos;s Telemedicine Practice Guidelines 2020. The doctor may ask you to visit in person if your condition needs an examination. Some medicines can&apos;t be prescribed over video. The call is not recorded.</p>
          <label className="flex items-start gap-2"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-1" /> I agree to consult {a.doctor?.name} by video for {a.patient.name}.</label>
          <button onClick={() => consent.mutate()} disabled={!agree || consent.isPending} className="btn btn-primary">I agree</button>
        </div>
      ) : v.can_join ? (
        <div className="mt-4">
          <p className="text-sm text-ink-2">
            {v.doctor_joined ? <b className="text-brand">The doctor is in the room. Join now.</b> : "Wait in the room. The doctor joins when it's your turn."}
            {" "}If the call drops, tap the button again to rejoin.
          </p>
          <JoinVideoButton path={`/api/patient/appointments/${a.id}/video/join`} label={v.patient_joined ? "Rejoin video consult" : "Join video consult"} title={`Consult with ${a.doctor?.name ?? "your doctor"}`} className="btn btn-primary mt-3 h-12 px-6" onJoined={refresh} />
        </div>
      ) : (
        <p className="mt-4 text-sm text-ink-2">The room opens at <b>{time12(v.opens_at)}</b>, 10 minutes before your time. Use a phone or laptop with a camera, in a quiet place.</p>
      )}
    </div>
  );
}

/**
 * "How far am I?" from the browser's location (product review 2.1, the free option):
 * straight-line distance with a road factor at city speed. The position stays in the
 * browser; nothing is sent to our servers or to anyone else.
 */
function TravelEstimate({ clinic, onEstimate }: { clinic: { lat: number; lng: number }; onEstimate: (minutes: number) => void }) {
  const [state, setState] = useState<{ busy?: boolean; km?: number; minutes?: number; err?: string }>({});
  const estimate = () => {
    if (!("geolocation" in navigator)) return setState({ err: "This browser can't share its location." });
    setState({ busy: true });
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const km = haversineKm({ lat: pos.coords.latitude, lng: pos.coords.longitude }, clinic);
        const minutes = travelMinutes(km);
        onEstimate(minutes);
        setState({ km, minutes });
      },
      (e) => setState({ err: e.code === e.PERMISSION_DENIED ? "Location permission was refused. Pick your travel time above instead." : "Couldn't get your location. Pick your travel time above instead." }),
      { enableHighAccuracy: false, timeout: 10_000, maximumAge: 300_000 },
    );
  };
  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4 text-sm">
      <button onClick={estimate} disabled={state.busy} className="btn btn-ghost btn-sm">
        {state.busy ? <Spinner /> : <MapPin className="size-4" />} Estimate from my location
      </button>
      {state.km !== undefined && (
        <span className="text-ink-2">
          About <b className="num">{state.km < 10 ? state.km.toFixed(1) : Math.round(state.km)} km</b> away in a straight line, so allow about <b className="num">{state.minutes} min</b>. A rough guide: check traffic before you leave.
        </span>
      )}
      {state.err && <span className="text-warn">{state.err}</span>}
      {!state.km && !state.err && <span className="text-xs text-ink-3">Your location stays on this device.</span>}
    </div>
  );
}
