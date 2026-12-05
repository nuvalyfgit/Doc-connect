"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, BellRing, Building2, MapPin, ShieldCheck, Video } from "lucide-react";
import { OnTimeChip } from "@/components/patient/doctor-card";
import { FamilyMemberForm } from "@/components/patient/family";
import { useToast } from "@/components/providers";
import { Avatar, cx, Modal, PageLoader, Spinner, Stars, Token } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { dayLabel, rupees, shortDay, slotPeriod, time12 } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Appointment, Doctor, Profile, Slot } from "@/lib/types";

/** Doctor profile + booking ticket. Used by /doctors/[id] (marketplace) and /dr/[slug] (the doctor's own link). */
export function DoctorBooking({ lookup, via = "marketplace", standalone = false }: { lookup: string; via?: "marketplace" | "doctor_link"; standalone?: boolean }) {
  const params = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const qc = useQueryClient();
  const { data: me } = useMe("patient");

  const { data: d, isLoading, error } = useQuery({ queryKey: ["doctor", lookup], queryFn: () => api<Doctor>(lookup) });
  const id = d?.id;
  const [practiceId, setPracticeId] = useState<number | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [profileId, setProfileId] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [addingMember, setAddingMember] = useState(false);

  // Keep the chosen clinic and slot in the address bar (without a navigation or a history
  // entry), so any way out to sign in or sign up, including the header's buttons, brings
  // the patient back to this exact slot (product review 2.8). The effects below already
  // read ?practice= and ?slot= on arrival.
  function remember(practice: number | null, slotStart: string | null) {
    const q = new URLSearchParams(window.location.search);
    if (practice) q.set("practice", String(practice)); else q.delete("practice");
    if (slotStart) q.set("slot", slotStart); else q.delete("slot");
    const qs = q.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${qs ? `?${qs}` : ""}`);
  }

  useEffect(() => {
    if (d && practiceId === null) {
      const want = Number(params.get("practice"));
      setPracticeId(d.practices.find((p) => p.id === want)?.id ?? d.practices[0]?.id ?? null);
    }
  }, [d, practiceId, params]);

  const practice = d?.practices.find((p) => p.id === practiceId) ?? null;
  const { data: slotData, isFetching: slotsLoading } = useQuery({
    queryKey: ["slots", id, practiceId],
    queryFn: () => api<{ days: { date: string; slots: Slot[] }[] }>(`/api/doctors/${id}/slots?practice_id=${practiceId}&days=7`),
    enabled: !!practiceId && !!id,
  });
  const { data: profiles } = useQuery({ queryKey: ["profiles"], queryFn: () => api<Profile[]>("/api/patient/profiles"), enabled: !!me });

  // Pick the preselected slot from the search page, else the first day with space.
  useEffect(() => {
    if (!slotData) return;
    const pre = params.get("slot");
    const preDay = pre ? slotData.days.find((x) => x.date === pre.slice(0, 10)) : null;
    const preSlot = preDay?.slots.find((s) => s.start === pre && s.available) ?? null;
    if (preSlot && preDay) {
      setDay(preDay.date);
      setSlot(preSlot);
    } else {
      setDay((cur) => (cur && slotData.days.some((x) => x.date === cur) ? cur : slotData.days.find((x) => x.slots.some((s) => s.available))?.date ?? slotData.days[0]?.date ?? null));
      setSlot(null);
    }
  }, [slotData, params]);

  useEffect(() => {
    if (profiles && profileId === null) setProfileId(profiles.find((p) => p.relation === "self")?.id ?? profiles[0]?.id ?? null);
  }, [profiles, profileId]);

  // Memoised so the `grouped` useMemo below has a stable dependency; `?? []` would
  // otherwise produce a fresh array on every render and defeat it.
  const daySlots = useMemo(
    () => slotData?.days.find((x) => x.date === day)?.slots ?? [],
    [slotData, day],
  );
  const grouped = useMemo(() => {
    const g: Record<string, Slot[]> = {};
    for (const s of daySlots) (g[slotPeriod(s.start)] ??= []).push(s);
    return g;
  }, [daySlots]);

  const book = useMutation({
    mutationFn: () => post<Appointment>("/api/patient/appointments", { practice_id: practiceId, start_at: slot!.start, profile_id: profileId, reason, via }),
    onSuccess: (a) => {
      toast(`Booked. Token ${a.token_no} with ${d?.name}`);
      qc.invalidateQueries({ queryKey: ["slots"] });
      qc.invalidateQueries({ queryKey: ["my-appointments"] });
      router.push(`/appointments/${a.id}?new=1`);
    },
    onError: (e) => {
      toast(e instanceof ApiError ? e.message : "Booking failed", "err");
      qc.invalidateQueries({ queryKey: ["slots"] });
      setSlot(null);
    },
  });

  if (isLoading) return <PageLoader />;
  if (error || !d) return <div className="mx-auto max-w-3xl px-6 py-24 text-center"><h1 className="display text-4xl font-bold">Doctor not found</h1><Link href="/doctors" className="btn btn-primary mt-6">Back to search</Link></div>;

  const selfPath = standalone && d.slug ? `/dr/${d.slug}` : `/doctors/${d.id}`;
  const loginHref = `/login?next=${encodeURIComponent(`${selfPath}?practice=${practiceId ?? ""}${slot ? `&slot=${slot.start}` : ""}`)}`;

  return (
    <div className="mx-auto grid max-w-7xl gap-10 px-4 pb-10 pt-10 sm:px-6 lg:grid-cols-[1fr_520px] xl:grid-cols-[1fr_560px]">
      {/* ------------------------------------------------ profile */}
      <div>
        {!standalone && <Link href="/doctors" className="text-sm font-semibold text-ink-3 hover:text-ink">← All doctors</Link>}
        <div className="mt-6 flex flex-col gap-6 sm:flex-row sm:items-end">
          <Avatar name={d.name} size={120} />
          <div>
            <div className="eyebrow text-brand">{d.specialty.name}</div>
            <h1 className="display mt-2 text-5xl font-extrabold sm:text-4xl">{d.name}</h1>
            <div className="mt-2 text-ink-2">{d.title}</div>
          </div>
        </div>

        <div className="mt-8 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-4">
          {[
            [d.on_time_pct !== null ? `${d.on_time_pct}%` : "New", "start on time"],
            [d.rating !== null ? d.rating.toFixed(1) : "—", `${d.review_count} verified reviews`],
            [String(d.patients_seen), "visits on DocConnect"],
            [`${d.experience_years}y`, "experience"],
          ].map(([a, b]) => (
            <div key={b} className="bg-white p-5">
              <div className="num text-3xl font-bold">{a}</div>
              <div className="mt-1 text-xs font-semibold text-ink-3">{b}</div>
            </div>
          ))}
        </div>

        <div className="mt-6 flex flex-wrap gap-2">
          <OnTimeChip pct={d.on_time_pct} />
          {d.languages.map((l) => <span key={l} className="chip bg-white font-medium text-ink-2 ring-1 ring-line">Speaks {l}</span>)}
        </div>

        <div className="mt-8 flex items-start gap-3 rounded-2xl bg-mint-50 p-4 text-sm">
          <ShieldCheck className="mt-0.5 size-5 shrink-0 text-brand" />
          <div>
            <div className="font-bold">Registration verified</div>
            <div className="text-ink-2"><span className="num">{d.registration_no}</span> · {d.council}</div>
          </div>
        </div>

        {d.bio && <p className="mt-8 max-w-2xl text-lg leading-relaxed text-ink-2">{d.bio}</p>}

        <div className="mt-10 space-y-3">
          <div className="eyebrow text-ink-3">Where to see {d.name.split(" ").slice(0, 2).join(" ")}</div>
          {d.practices.map((p) => (
            <div key={p.id} className="flex items-center justify-between gap-4 rounded-2xl border border-line p-4">
              <div className="flex items-center gap-3">
                <span className="grid size-10 place-items-center rounded-xl bg-mint-100 text-brand">{p.mode === "video" ? <Video className="size-5" /> : <Building2 className="size-5" />}</span>
                <div>
                  <div className="font-bold">{p.mode === "video" ? "Video consult" : p.clinic?.name}</div>
                  <div className="flex items-center gap-1 text-sm text-ink-3">
                    {p.clinic ? <><MapPin className="size-3.5" /> {p.clinic.address}, {p.clinic.locality}, {p.clinic.city}</> : "From anywhere, in your browser"}
                  </div>
                </div>
              </div>
              <div className="num text-lg font-bold">{rupees(p.fee)}</div>
            </div>
          ))}
        </div>

        <div className="mt-12">
          <h2 className="display text-3xl font-bold">What patients said</h2>
          <p className="mt-1 text-sm text-ink-3">Only patients with a completed visit can review.</p>
          <div className="mt-6 grid gap-3 sm:grid-cols-2">
            {d.reviews?.length ? d.reviews.map((r, i) => (
              <figure key={i} className="rounded-2xl border border-line p-5">
                <div className="flex items-center justify-between">
                  <Stars value={r.rating} />
                  <span className="eyebrow text-ink-3">{r.mode === "video" ? "Video" : "In clinic"}</span>
                </div>
                <blockquote className="mt-3 text-ink-2">{r.comment || "No comment, just stars."}</blockquote>
                <figcaption className="mt-3 text-xs text-ink-3">{dayLabel(r.created_at)}</figcaption>
              </figure>
            )) : <div className="text-ink-3">No reviews yet.</div>}
          </div>
        </div>
      </div>

      {/* ------------------------------------------------ booking ticket */}
      {/* Product review 2.10: wider, bigger slots, and no tiny inner scroll. On a short
          screen the whole ticket scrolls, so Confirm is always reachable. */}
      <aside className="drop-shadow-[8px_8px_0_var(--color-brand)] lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)] lg:self-start lg:overflow-y-auto">
        <div className="ticket [--cut:58%]">
          <div className="p-6 sm:p-7">
            <h2 className="display text-2xl font-bold">Book a visit</h2>
            {d.practices.length > 1 && (
              <div className="mt-4 grid grid-cols-2 gap-1 rounded-2xl bg-mint-50 p-1">
                {d.practices.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => { setPracticeId(p.id); setSlot(null); setDay(null); remember(p.id, null); }}
                    className={cx("flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-bold transition", p.id === practiceId ? "bg-white shadow-sm ring-1 ring-line" : "text-ink-3")}
                  >
                    {p.mode === "video" ? <Video className="size-4" /> : <Building2 className="size-4" />}
                    {p.mode === "video" ? "Video" : "In clinic"} · <span className="num">{rupees(p.fee)}</span>
                  </button>
                ))}
              </div>
            )}

            <div className="scrollbar-none -mx-1 mt-5 flex gap-2 overflow-x-auto px-1 pb-1">
              {slotData?.days.map((x) => {
                const free = x.slots.filter((s) => s.available).length;
                const sd = shortDay(x.date);
                return (
                  <button
                    key={x.date}
                    disabled={!free}
                    onClick={() => { setDay(x.date); setSlot(null); remember(practiceId, null); }}
                    className={cx(
                      "flex w-[4.75rem] shrink-0 flex-col items-center rounded-2xl border py-3 transition",
                      day === x.date ? "border-line bg-ink text-white" : free ? "border-line hover:border-brand" : "border-line opacity-40",
                    )}
                  >
                    <span className="eyebrow !text-[10px] opacity-70">{sd.dow}</span>
                    <span className="display text-2xl font-bold">{sd.date}</span>
                    <span className={cx("text-[10px] font-bold", day === x.date ? "text-lime" : "text-brand")}>{free ? `${free} free` : "full"}</span>
                  </button>
                );
              })}
            </div>

            <div className="mt-5 space-y-5 lg:max-h-96 lg:overflow-y-auto lg:pr-1">
              {slotsLoading && !slotData ? <div className="py-8 text-center"><Spinner /></div> : null}
              {Object.entries(grouped).map(([period, list]) => (
                <div key={period}>
                  <div className="eyebrow mb-2 text-ink-3">{period}</div>
                  <div className="grid grid-cols-3 gap-2 min-[400px]:grid-cols-4">
                    {list.map((s) => (
                      <button
                        key={s.start}
                        disabled={!s.available}
                        onClick={() => { setSlot(s); remember(practiceId, s.start); }}
                        className={cx(
                          "num h-12 rounded-xl text-sm font-bold transition",
                          slot?.start === s.start ? "bg-brand text-white ring-2 ring-brand ring-offset-2" : s.available ? "bg-mint-50 text-brand-700 hover:bg-mint-100" : "cursor-not-allowed bg-white text-ink-3/50 line-through ring-1 ring-line",
                        )}
                      >
                        {time12(s.start).replace(" ", "")}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
              {slotData && daySlots.length === 0 && <div className="py-6 text-center text-sm text-ink-3">Not working this day.</div>}
            </div>
          </div>

          {me && practice && day && <WaitlistNudge practiceId={practice.id} day={day} profileId={profileId} />}

          <div className="perf mx-6" />

          <div className="p-6">
            {slot && practice ? (
              <div className="flex items-end justify-between">
                <div>
                  <div className="eyebrow text-ink-3">Your token</div>
                  <Token n={slot.token} className="text-4xl leading-none" />
                </div>
                <div className="text-right">
                  <div className="font-bold">{dayLabel(slot.start)}, {time12(slot.start)}</div>
                  <div className="text-sm text-ink-3">{practice.mode === "video" ? "Video consult" : practice.clinic?.locality} · <span className="num">{rupees(practice.fee)}</span></div>
                </div>
              </div>
            ) : (
              <div className="text-sm text-ink-3">Pick a time above. Your token number is your place in the doctor&apos;s line.</div>
            )}

            {me ? (
              <div className="mt-5 space-y-3">
                <label className="block">
                  <span className="label">Who is this for?</span>
                  <select
                    value={profileId ?? ""}
                    onChange={(e) => (e.target.value === "add" ? setAddingMember(true) : setProfileId(Number(e.target.value)))}
                    className="field h-11"
                  >
                    {profiles?.map((p) => <option key={p.id} value={p.id}>{p.name}{p.relation !== "self" ? ` (${p.relation})` : " (you)"}</option>)}
                    {(profiles?.length ?? 0) < 8 && <option value="add">+ Add a family member…</option>}
                  </select>
                </label>
                <label className="block">
                  <span className="label">What&apos;s it about? <span className="font-normal text-ink-3">(optional)</span></span>
                  <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} placeholder="e.g. rash on arm for a week" className="field h-11" />
                </label>
                <button disabled={!slot || book.isPending} onClick={() => book.mutate()} className="btn btn-primary btn-pop h-13 w-full py-3.5 text-base">
                  {book.isPending ? <Spinner className="text-white" /> : <>Confirm booking <ArrowRight className="size-4" /></>}
                </button>
                <p className="text-center text-xs text-ink-3">Pay at the clinic. Free cancellation until your slot.</p>
              </div>
            ) : (
              <Link href={loginHref} className="btn btn-primary btn-pop mt-5 h-12 w-full text-base">
                Sign in to book <ArrowRight className="size-4" />
              </Link>
            )}
            <Modal open={addingMember} onClose={() => setAddingMember(false)} title="Add a family member">
              <FamilyMemberForm
                onCancel={() => setAddingMember(false)}
                onSaved={(p) => {
                  setProfileId(p.id);
                  setAddingMember(false);
                  toast(`${p.name} added. This visit is for them.`);
                }}
              />
            </Modal>
          </div>
        </div>
      </aside>
    </div>
  );
}

function WaitlistNudge({ practiceId, day, profileId }: { practiceId: number; day: string; profileId: number | null }) {
  const toast = useToast();
  const [done, setDone] = useState<string | null>(null);
  const join = useMutation({
    mutationFn: () => post("/api/patient/waitlist", { practice_id: practiceId, latest_date: day, profile_id: profileId }),
    onSuccess: () => { setDone(day); toast("You're on the waitlist. We'll ping you if a slot opens."); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't join the waitlist", "err"),
  });
  if (done === day) {
    return (
      <div className="mx-6 mb-5 flex items-center gap-2 rounded-2xl bg-mint-100 px-4 py-3 text-sm font-semibold text-brand-800">
        <BellRing className="size-4" /> We&apos;ll ping you if anything opens up to {dayLabel(day)}.
      </div>
    );
  }
  return (
    <button onClick={() => join.mutate()} disabled={join.isPending} className="mx-6 mb-5 flex w-[calc(100%-3rem)] items-center gap-3 rounded-2xl border border-dashed border-mint-300 px-4 py-3 text-left text-sm transition hover:border-brand hover:bg-mint-50">
      <BellRing className="size-4 shrink-0 text-brand" />
      <span><b>Want an earlier time?</b> <span className="text-ink-3">Get pinged the moment someone cancels, up to {dayLabel(day)}.</span></span>
    </button>
  );
}