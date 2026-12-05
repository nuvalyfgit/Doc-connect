"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Building2, Check, Clock3, FileUp, Hospital, Landmark, LogOut, Pencil, Plus, Send, ShieldCheck, Trash2, X } from "lucide-react";
import { useToast } from "@/components/providers";
import { cx, Field, Logo, PageLoader, Spinner, StatusPill } from "@/components/ui";
import { api, ApiError, del, post, put } from "@/lib/api";
import { useLogout, useMe } from "@/lib/session";
import type { Doc, Onboarding, Workplace, WorkplaceKind } from "@/lib/types";
import { parseLatLng } from "@/lib/geo";
import { gatePill, GATE_LABEL, LINK_LABEL, WEEKDAYS } from "@/lib/verification";

const KEY = ["doctor-onboarding"];
const DAYS = WEEKDAYS;
const SLOTS = [5, 10, 15, 20, 30];
type Options = { systems: { value: string; label: string; register: string; degree: string; councils: string[] }[]; states: string[] };
const KINDS: { value: WorkplaceKind; title: string; body: string; icon: typeof Building2 }[] = [
  { value: "private_hospital", title: "Private hospital", body: "ROHINI ID, or its registration certificate", icon: Hospital },
  { value: "public_hospital", title: "Government hospital", body: "Pick it from the national hospital list", icon: Landmark },
  { value: "clinic", title: "Clinic", body: "Establishment certificate or trade/health licence", icon: Building2 },
];
const GATE = GATE_LABEL;
const LINK = LINK_LABEL;
const pill = gatePill;
const err = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong");

function useSave<T>(fn: (b: T) => Promise<Onboarding>, ok: string) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => { qc.setQueryData(KEY, r); qc.invalidateQueries({ queryKey: ["me", "doctor"] }); if (ok) toast(ok); },
    onError: (e) => toast(err(e), "err"),
  });
}

export default function DoctorOnboarding() {
  const { data: me } = useMe("doctor", { required: true });
  const logout = useLogout("doctor");
  const { data: s } = useQuery({ queryKey: KEY, queryFn: () => api<Onboarding>("/api/doctor/onboarding"), enabled: !!me });
  const { data: opts } = useQuery({ queryKey: ["verify-options"], queryFn: () => api<Options>("/api/verification/options") });
  if (!me || !s || !opts) return <PageLoader />;
  const p = s.profile.status;
  const steps: [string, boolean][] = [
    ["Mobile verified", true],
    ["I. Your profile", p === "verified"],
    ["II. Facility checked", s.workplaces.some((w) => w.status === "verified")],
    ["III. Facility confirms you", s.workplaces.some((w) => w.confirm_status === "approved")],
    ["Verified badge", s.status === "verified"],
  ];
  return (
    <div className="min-h-dvh bg-mint-50">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4 sm:px-8">
          <Logo href="/doctor/onboarding" />
          <div className="flex items-center gap-3 text-sm text-ink-3">
            <span className="num hidden sm:inline">{s.phone}</span>
            <button onClick={logout} className="btn btn-ghost btn-sm"><LogOut className="size-4" /> Sign out</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
        <div className="eyebrow text-brand">Doctor verification</div>
        <h1 className="display mt-1.5 text-4xl font-extrabold sm:text-5xl">Get verified on DocConnect</h1>
        <Banner s={s} />
        <div className="mt-8 grid gap-8 lg:grid-cols-[260px_1fr]">
          <aside className="lg:sticky lg:top-6 lg:self-start">
            <ol className="space-y-1 rounded-2xl border border-line bg-white p-3">
              {steps.map(([label, done], i) => (
                <li key={label} className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold">
                  <span className={cx("grid size-6 shrink-0 place-items-center rounded-full text-xs", done ? "bg-brand text-white" : "bg-mint-100 text-brand-800")}>{done ? <Check className="size-3.5" /> : i + 1}</span>
                  <span className={done ? "text-ink" : "text-ink-2"}>{label}</span>
                </li>
              ))}
            </ol>
            <p className="mt-3 px-1 text-xs leading-5 text-ink-3">Patients see you with the Verified badge once your profile is verified and at least one facility is checked and has confirmed you. Only those facilities take bookings.</p>
          </aside>
          <div className="space-y-6">
            <ProfileSection s={s} opts={opts} />
            {s.identity && <Evidence s={s} />}
            {s.identity && <Facilities s={s} opts={opts} />}
            {s.workplaces.length > 0 && (
              <section className="space-y-4">
                <Head title="Schedule and fee" sub="Weekly hours and fee for each facility. Patients pay the fee at the facility." />
                {s.workplaces.map((w) => <ScheduleEditor key={w.id} w={w} editable={s.profile.status !== "suspended"} />)}
              </section>
            )}
            <SubmitSection s={s} />
          </div>
        </div>
      </main>
    </div>
  );
}

function Banner({ s }: { s: Onboarding }) {
  const p = s.profile;
  if (s.status === "verified")
    return (
      <div className="mt-6 flex flex-wrap items-center gap-3 rounded-2xl bg-mint-100 px-5 py-4 text-sm text-brand-800">
        <ShieldCheck className="size-5" /> <b>You&apos;re verified.</b> Patients can book you at your confirmed facilities.
        <Link href="/doctor" className="btn btn-primary btn-sm ml-auto">Open your dashboard <ArrowRight className="size-4" /></Link>
      </div>
    );
  if (p.status === "suspended") return <div className="mt-6 rounded-2xl bg-[#fef2f2] px-5 py-4 text-sm text-danger"><b>Your account is suspended.</b> {p.note} Contact our team to be reviewed again.</div>;
  if (p.status === "rejected") return <Appeal s={s} />;
  if (p.status === "needs_info") return <div className="mt-6 rounded-2xl bg-[#fffbeb] px-5 py-4 text-sm text-warn"><b>We need one more document.</b> {p.note}</div>;
  if (p.status === "in_review")
    return <div className="mt-6 flex items-start gap-3 rounded-2xl bg-[#fffbeb] px-5 py-4 text-sm text-warn"><Clock3 className="mt-0.5 size-5 shrink-0" /><div><b>Your profile is with our team.</b> {p.note ?? "We aim to finish within 24 hours."}</div></div>;
  return <p className="mt-3 max-w-2xl text-ink-2">Three checks: your registration, your facility, and the facility confirming you consult there. Everything you save is kept, so you can stop and come back.</p>;
}

function Appeal({ s }: { s: Onboarding }) {
  const [note, setNote] = useState("");
  const send = useSave((b: object) => post<Onboarding>("/api/doctor/onboarding/appeal", b), "Appeal sent. A second admin will review it.");
  return (
    <div className="mt-6 rounded-2xl bg-[#fef2f2] px-5 py-4 text-sm text-danger">
      <b>Your profile wasn&apos;t approved.</b> {s.profile.note}
      <div className="mt-1 text-ink-2">Fix your details and submit again, or appeal to a second admin.</div>
      {s.profile.appealed ? (
        <div className="mt-3 text-ink-2">{s.profile.appeal_note ? "Your appeal is with a second admin." : "Your appeal has been decided."}</div>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={400} placeholder="Why should the decision change?" className="field h-10 min-w-0 flex-1 text-ink" />
          <button onClick={() => send.mutate({ note })} disabled={note.trim().length < 10 || send.isPending} className="btn btn-ghost btn-sm">Appeal</button>
        </div>
      )}
    </div>
  );
}

function Head({ title, sub, right }: { title: string; sub?: string; right?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div><h2 className="display text-2xl font-bold">{title}</h2>{sub && <p className="mt-1 text-sm text-ink-3">{sub}</p>}</div>
      {right}
    </div>
  );
}

function Upload({ kind, label, workplaceId, have, accept = "application/pdf,image/jpeg,image/png" }: { kind: string; label: string; workplaceId?: number; have?: Doc; accept?: string }) {
  const save = useSave((f: File) => {
    const fd = new FormData();
    fd.append("kind", kind);
    if (workplaceId) fd.append("workplace_id", String(workplaceId));
    fd.append("file", f);
    return api<Onboarding>("/api/doctor/onboarding/documents", { method: "POST", body: fd });
  }, `${label} uploaded`);
  return (
    <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-dashed border-line bg-white px-4 py-3 text-sm hover:border-brand">
      {save.isPending ? <Spinner /> : have ? <Check className="size-4 text-brand" /> : <FileUp className="size-4 text-ink-3" />}
      <span className="min-w-0 flex-1"><b>{label}</b><span className="block truncate text-xs text-ink-3">{have ? `${have.filename} · tap to replace` : "PDF, JPG or PNG, up to 10 MB"}</span></span>
      {have?.url && <a href={have.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="text-xs font-semibold text-brand">View</a>}
      <input type="file" accept={accept} className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) save.mutate(f); e.target.value = ""; }} />
    </label>
  );
}

// ---------------------------------------------------------------- gate I: profile

function ProfileSection({ s, opts }: { s: Onboarding; opts: Options }) {
  const { data: specs } = useQuery({ queryKey: ["specialties"], queryFn: () => api<{ id: number; name: string }[]>("/api/specialties") });
  const id = s.identity;
  const [editing, setEditing] = useState(!id);
  const [system, setSystem] = useState(id?.system_of_medicine ?? "allopathy");
  const save = useSave((b: object) => put<Onboarding>("/api/doctor/onboarding/identity", b), "Profile saved");
  const sys = opts.systems.find((x) => x.value === system)!;
  const status = s.profile.status;

  if (id && (!editing || !s.editable))
    return (
      <section className="rounded-2xl border border-line bg-white p-6">
        <Head title="I. Your profile" right={<div className="flex items-center gap-2"><StatusPill status={pill(status)} label={GATE[status]} />{s.editable && <button onClick={() => setEditing(true)} className="btn btn-ghost btn-sm">Edit</button>}</div>} />
        <dl className="mt-5 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
          {[["Name", id.full_name], ["System of medicine", opts.systems.find((x) => x.value === id.system_of_medicine)?.label ?? "—"], ["Department", id.specialty],
            ["Qualifications", id.title], ["Registration ID", id.registration_no], ["Council", id.council], ["Experience", `${id.experience_years} years`], ["Languages", id.languages.join(", ")]]
            .map(([k, v]) => <div key={k}><dt className="eyebrow text-ink-3">{k}</dt><dd className="mt-0.5 font-semibold">{v}</dd></div>)}
        </dl>
        {status === "verified" && s.editable && <p className="mt-4 text-xs text-ink-3">Changing your council or registration ID sends your profile back for review, and hides your badge until it&apos;s checked again.</p>}
      </section>
    );

  return (
    <section className="rounded-2xl border border-line bg-white p-6">
      <Head title="I. Your profile" sub="Exactly as on your registration. Our team checks it against the central register." />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
          save.mutate({
            ...f, system_of_medicine: system, specialty_id: system === "allopathy" ? Number(f.specialty_id) : null,
            experience_years: Number(f.experience_years || 0), registration_year: f.registration_year ? Number(f.registration_year) : null,
            email: f.email || null, gender: f.gender || null, languages: (f.languages || "").split(",").map((x) => x.trim()).filter(Boolean),
          }, { onSuccess: () => setEditing(false) });
        }}
        className="mt-5 grid gap-4 sm:grid-cols-2"
      >
        <Field label="System of medicine">
          <select value={system} onChange={(e) => setSystem(e.target.value)} className="field">{opts.systems.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}</select>
        </Field>
        {system === "allopathy" ? (
          <Field label="Department">
            <select name="specialty_id" required defaultValue={id?.specialty_id ?? ""} className="field">
              <option value="" disabled>Pick your department</option>
              {specs?.filter((x) => x.name !== "Dentist" && x.name !== "Homoeopath").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          </Field>
        ) : <div />}
        <Field label="Full name"><input name="full_name" required minLength={3} defaultValue={id?.full_name.replace(/^Dr\.\s*/, "")} className="field" /></Field>
        <Field label="Educational qualifications" hint="Your base degree first, then any others">
          <input key={system} name="title" required minLength={2} defaultValue={id?.system_of_medicine === system ? id.title : sys.degree} className="field" />
        </Field>
        <Field label={`Registration ID (${sys.register})`}><input name="registration_no" required minLength={3} defaultValue={id?.registration_no} className="field num" /></Field>
        <Field label="Medical council">
          <select key={system} name="council" required defaultValue={id?.system_of_medicine === system ? id.council : ""} className="field">
            <option value="" disabled>Pick your state council</option>
            {sys.councils.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </Field>
        <Field label="Year of registration" hint="Optional"><input name="registration_year" type="number" min={1950} max={2100} defaultValue={id?.registration_year ?? ""} className="field num" /></Field>
        <Field label="Years of experience"><input name="experience_years" type="number" min={0} max={70} defaultValue={id?.experience_years ?? ""} className="field num" /></Field>
        <Field label="Gender"><select name="gender" defaultValue={id?.gender ?? ""} className="field"><option value="">Prefer not to say</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></select></Field>
        <Field label="Languages" hint="Separate with commas"><input name="languages" defaultValue={id?.languages.join(", ") ?? "English"} className="field" /></Field>
        <Field label="Email" hint="Optional"><input name="email" type="email" defaultValue={id?.email ?? ""} className="field" /></Field>
        <div className="sm:col-span-2"><Field label="Short bio" hint="Optional, shown on your public profile"><textarea name="bio" rows={3} maxLength={1000} defaultValue={id?.bio} className="field h-auto py-3" /></Field></div>
        <div className="flex justify-end gap-2 sm:col-span-2">
          {id && <button type="button" onClick={() => setEditing(false)} className="btn btn-ghost">Cancel</button>}
          <button disabled={save.isPending} className="btn btn-primary">{save.isPending ? <Spinner className="text-white" /> : "Save profile"}</button>
        </div>
      </form>
    </section>
  );
}

function Evidence({ s }: { s: Onboarding }) {
  const docs = Object.fromEntries(s.documents.map((d) => [d.kind, d]));
  const toggle = useSave((b: object) => put<Onboarding>("/api/doctor/onboarding/digilocker", b), "");
  const degree = s.identity?.title.split(",")[0] ?? "degree";
  return (
    <section className="rounded-2xl border border-line bg-white p-6">
      <Head title="Documents" sub="Stored privately. Only our verification team can open them, and only your photo is shown publicly." />
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <Upload kind="gov_id" label="Government ID" have={docs.gov_id} />
        <Upload kind="photo" label="Professional photo" have={docs.photo} accept="image/jpeg,image/png" />
      </div>
      {s.profile.status === "needs_info" && (
        <div className="mt-5 rounded-2xl bg-mint-50 p-4">
          <p className="text-sm text-ink-2">{s.profile.digilocker_prompt}</p>
          {!s.profile.digilocker_unavailable && <div className="mt-3"><Upload kind="digilocker_cert" label="DigiLocker State Council Registration Certificate" have={docs.digilocker_cert} /></div>}
          <label className="mt-3 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={s.profile.digilocker_unavailable} onChange={(e) => toggle.mutate({ unavailable: e.target.checked })} />
            My State Council is not available on DigiLocker
          </label>
          {s.profile.digilocker_unavailable && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Upload kind="state_cert" label="State Registration Certificate (high-resolution scan)" have={docs.state_cert} />
              <Upload kind="degree_cert" label={`University ${degree} degree certificate`} have={docs.degree_cert} />
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- gates II and III: facilities

function Facilities({ s, opts }: { s: Onboarding; opts: Options }) {
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [kind, setKind] = useState<WorkplaceKind>("clinic");
  const [state, setState] = useState("Tamil Nadu");
  const [district, setDistrict] = useState("");
  const [q, setQ] = useState("");
  const [ogd, setOgd] = useState<{ id: number; name: string; address: string; pincode: string | null } | null>(null);
  const { data: hits } = useQuery({
    queryKey: ["ogd", q, state, district], enabled: kind === "public_hospital" && q.length >= 3 && !ogd,
    queryFn: () => api<{ id: number; name: string; address: string; district: string; pincode: string | null }[]>(`/api/facilities/ogd?q=${encodeURIComponent(q)}&state=${encodeURIComponent(state)}&district=${encodeURIComponent(district)}`),
  });
  const add = useSave((b: object) => post<Onboarding>("/api/doctor/onboarding/workplaces", b), "Facility added");
  const resend = useSave((id: number) => post<Onboarding>(`/api/doctor/onboarding/workplaces/${id}/resend`), "New link sent");
  const remove = useSave((id: number) => del<Onboarding>(`/api/doctor/onboarding/workplaces/${id}`), "Facility removed");
  const locked = s.profile.status === "suspended";

  return (
    <section className="rounded-2xl border border-line bg-white p-6">
      <Head title="II and III. Where you consult" sub="We check each facility, then its reception confirms you work there by a one-time link."
        right={!adding && !locked && <button onClick={() => setAdding(true)} className="btn btn-ghost btn-sm shrink-0"><Plus className="size-4" /> Add facility</button>} />
      <ul className="mt-5 space-y-3">
        {s.workplaces.map((w) => {
          const docs = Object.fromEntries(w.documents.map((d) => [d.kind, d]));
          return (
            <li key={w.id} className="rounded-2xl border border-line p-4">
              <div className="flex flex-wrap items-start gap-3">
                <div className="min-w-0 flex-1">
                  <div className="font-bold">{w.clinic.name} {w.bookable && <span className="eyebrow ml-1 text-brand">· bookable</span>}</div>
                  <div className="text-sm text-ink-3">{w.clinic.address}, {w.district}, {w.state} {w.pincode}</div>
                  <div className="mt-1 text-xs text-ink-3">Reception: {[w.reception_phone, w.reception_email].filter(Boolean).join(" · ")}{w.rohini_id ? ` · ROHINI ${w.rohini_id}` : ""}</div>
                </div>
                <div className="flex flex-col items-end gap-1">
                  <span className="text-xs text-ink-3">Facility <StatusPill status={pill(w.status)} label={GATE[w.status]} /></span>
                  <span className="text-xs text-ink-3">Reception <StatusPill status={pill(w.confirm_status)} label={LINK[w.confirm_status]} /></span>
                </div>
                {!locked && editing !== w.id && <button onClick={() => setEditing(w.id)} className="grid size-9 place-items-center rounded-lg text-ink-3 hover:text-brand" aria-label={`Edit ${w.clinic.name}`}><Pencil className="size-4" /></button>}
                {!w.bookable && <button onClick={() => { if (window.confirm(`Remove ${w.clinic.name}?`)) remove.mutate(w.id); }} className="grid size-9 place-items-center rounded-lg text-ink-3 hover:text-danger" aria-label="Remove"><Trash2 className="size-4" /></button>}
              </div>
              {editing === w.id && <FacilityEdit w={w} opts={opts} onDone={() => setEditing(null)} />}
              {w.note && <p className="mt-3 rounded-xl bg-[#fffbeb] px-3 py-2 text-sm text-warn">{w.note}</p>}
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {w.kind === "clinic" && <Upload kind="facility_cert" workplaceId={w.id} label="Establishment certificate or trade/health licence" have={docs.facility_cert} />}
                {w.kind === "private_hospital" && !w.rohini_id && <Upload kind="facility_cert" workplaceId={w.id} label="Clinical establishment / nursing home certificate" have={docs.facility_cert} />}
                {w.kind === "public_hospital" && !w.ogd_hospital_id && <Upload kind="letterhead" workplaceId={w.id} label="Hospital letterhead" have={docs.letterhead} />}
              </div>
              {w.confirm_status === "sent" && w.link_channel === "email" && (
                <p className="mt-3 text-xs text-ink-3">We emailed the confirmation link to {w.reception_email}. Ask them to check their inbox (and spam).</p>
              )}
              {w.confirm_status === "sent" && w.link_channel === "none" && (
                <p className="mt-3 rounded-xl bg-[#fffbeb] px-3 py-2 text-sm text-warn">
                  We can&apos;t send text messages yet, so the link hasn&apos;t reached {w.reception_phone ?? "the reception"}. Add the reception&apos;s email (the pencil above) and we&apos;ll email it, or our team will confirm with them by phone.
                </p>
              )}
              {["sent", "expired", "declined"].includes(w.confirm_status) && (
                <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-ink-3">
                  {w.dev_link && <span className="rounded-lg border border-dashed border-brand/40 px-2 py-1">Test mode, no SMS sent. Reception link: <a href={w.dev_link} target="_blank" rel="noreferrer" className="font-semibold text-brand">{w.dev_link.slice(0, 22)}…</a></span>}
                  {w.sends_left > 0 && <button onClick={() => resend.mutate(w.id)} className="btn btn-ghost btn-sm"><Send className="size-3.5" /> Send the link again ({w.sends_left} left)</button>}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      {adding && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
            add.mutate({ ...f, kind, state, district, name: ogd?.name ?? f.name, ogd_hospital_id: ogd?.id ?? null,
              reception_phone: f.reception_phone || null, reception_email: f.reception_email || null, rohini_id: f.rohini_id || null },
            { onSuccess: () => { setAdding(false); setOgd(null); setQ(""); } });
          }}
          className="mt-5 space-y-4 rounded-2xl bg-mint-50 p-4"
        >
          <div className="grid gap-2 sm:grid-cols-3">
            {KINDS.map((k) => (
              <button type="button" key={k.value} onClick={() => { setKind(k.value); setOgd(null); }} className={cx("rounded-2xl border bg-white p-4 text-left", kind === k.value ? "border-brand ring-2 ring-brand/20" : "border-line")}>
                <k.icon className="size-5 text-brand" /><div className="mt-2 text-sm font-bold">{k.title}</div><div className="mt-0.5 text-xs text-ink-3">{k.body}</div>
              </button>
            ))}
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="State"><select value={state} onChange={(e) => setState(e.target.value)} className="field">{opts.states.map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="District"><input value={district} onChange={(e) => setDistrict(e.target.value)} required minLength={2} className="field" /></Field>
            <Field label="Pincode"><input name="pincode" required pattern="\d{6}" defaultValue={ogd?.pincode ?? ""} key={ogd?.id ?? "p"} className="field num" /></Field>
          </div>
          {kind === "public_hospital" ? (
            <Field label="Hospital name" hint={ogd ? "Picked from the national hospital list. No further facility check needed." : "Start typing to search the national hospital list"}>
              <input value={ogd ? ogd.name : q} onChange={(e) => { setOgd(null); setQ(e.target.value); }} name="name" required minLength={3} className="field" />
              {!ogd && !!hits?.length && (
                <ul className="mt-1 divide-y divide-line overflow-hidden rounded-xl border border-line bg-white">
                  {hits.map((h) => <li key={h.id}><button type="button" onClick={() => setOgd(h)} className="w-full px-3 py-2 text-left text-sm hover:bg-mint-50"><b>{h.name}</b><span className="block text-xs text-ink-3">{h.address}, {h.district}</span></button></li>)}
                </ul>
              )}
            </Field>
          ) : (
            <Field label={kind === "clinic" ? "Clinic name" : "Hospital name"}><input name="name" required minLength={3} className="field" /></Field>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Full address"><input name="address" required minLength={5} defaultValue={ogd?.address ?? ""} key={`a${ogd?.id ?? ""}`} className="field" /></Field>
            <Field label="Area / locality" hint="Optional, helps patients find you"><input name="locality" className="field" /></Field>
            <Field label="Reception or admin phone" hint="Not your own number. We send the confirmation link here."><input name="reception_phone" type="tel" className="field" /></Field>
            <Field label="Reception or admin email" hint="At least one of phone or email"><input name="reception_email" type="email" className="field" /></Field>
            {kind === "private_hospital" && <Field label="ROHINI ID" hint="If there's none, upload the registration certificate after adding"><input name="rohini_id" className="field num" /></Field>}
          </div>
          {kind === "public_hospital" && !ogd && q.length >= 3 && <p className="text-xs text-ink-3">Not in the list? Add it anyway and upload the hospital letterhead. Our team checks it by hand.</p>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setAdding(false)} className="btn btn-ghost"><X className="size-4" /> Cancel</button>
            <button disabled={add.isPending} className="btn btn-primary">{add.isPending ? <Spinner className="text-white" /> : "Add facility"}</button>
          </div>
        </form>
      )}
    </section>
  );
}

/**
 * Correct a facility after adding it (product review 3.3). The server decides what
 * needs checking again; this form says so before saving, so nothing comes as a surprise.
 */
function FacilityEdit({ w, opts, onDone }: { w: Workplace; opts: Options; onDone: () => void }) {
  const save = useSave((b: object) => put<Onboarding>(`/api/doctor/onboarding/workplaces/${w.id}`, b), "Facility updated");
  const fromList = !!w.ogd_hospital_id;
  const [f, setF] = useState({
    name: w.clinic.name, address: w.clinic.address, locality: w.clinic.locality === w.district ? "" : w.clinic.locality,
    state: w.state, district: w.district, pincode: w.pincode,
    reception_phone: w.reception_phone ?? "", reception_email: w.reception_email ?? "", rohini_id: w.rohini_id ?? "",
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  // Map pin (review 2.1): lets patients' browsers estimate travel time. Changes at once.
  const [pinText, setPinText] = useState(w.clinic.latitude != null ? `${w.clinic.latitude}, ${w.clinic.longitude}` : "");
  const [locating, setLocating] = useState(false);
  const pin = pinText.trim() ? parseLatLng(pinText) : null;
  const pinBad = !!pinText.trim() && !pin;
  const hereNow = () => {
    setLocating(true);
    navigator.geolocation?.getCurrentPosition(
      (p) => { setPinText(`${p.coords.latitude.toFixed(6)}, ${p.coords.longitude.toFixed(6)}`); setLocating(false); },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 15_000 },
    );
  };
  const before = { name: w.clinic.name, address: w.clinic.address, state: w.state, district: w.district, pincode: w.pincode };
  const facilityChanged = (Object.keys(before) as (keyof typeof before)[]).some((k) => f[k].trim() !== before[k])
    || (w.kind === "private_hospital" && f.rohini_id.trim() !== (w.rohini_id ?? ""));
  const contactChanged = f.reception_phone.trim() !== (w.reception_phone ?? "") || f.reception_email.trim().toLowerCase() !== (w.reception_email ?? "");
  const recheck = facilityChanged || contactChanged;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (pinBad) return;
        if (recheck && w.bookable && !window.confirm(`Patients can't book you at ${w.clinic.name} until it's checked again. Bookings already made are kept. Save?`)) return;
        save.mutate({ ...f, reception_phone: f.reception_phone.trim() || null, reception_email: f.reception_email.trim() || null, rohini_id: f.rohini_id.trim() || null, latitude: pin?.lat ?? null, longitude: pin?.lng ?? null }, { onSuccess: onDone });
      }}
      className="mt-4 space-y-4 rounded-2xl bg-mint-50 p-4"
    >
      <fieldset disabled={fromList} className="grid gap-4 sm:grid-cols-2">
        <Field label={w.kind === "clinic" ? "Clinic name" : "Hospital name"}><input value={f.name} onChange={set("name")} required minLength={3} className="field" /></Field>
        <Field label="Full address"><input value={f.address} onChange={set("address")} required minLength={5} className="field" /></Field>
        <Field label="State"><select value={f.state} onChange={set("state")} className="field">{opts.states.map((x) => <option key={x}>{x}</option>)}</select></Field>
        <Field label="District"><input value={f.district} onChange={set("district")} required minLength={2} className="field" /></Field>
        <Field label="Pincode"><input value={f.pincode} onChange={set("pincode")} required pattern="\d{6}" className="field num" /></Field>
        {w.kind === "private_hospital" && <Field label="ROHINI ID" hint="Optional"><input value={f.rohini_id} onChange={set("rohini_id")} className="field num" /></Field>}
      </fieldset>
      {fromList && <p className="text-xs text-ink-3">Picked from the national hospital list, so the name and address come from there. If it&apos;s the wrong hospital, remove it and add the right one.</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Area / locality" hint="Optional, changes straight away"><input value={f.locality} onChange={set("locality")} maxLength={80} className="field" /></Field>
        <Field label="Map location" hint={pinBad ? "Paste a Google Maps link that shows the coordinates, or type them like 12.9716, 77.5946. Short maps.app.goo.gl links don't carry them." : "Optional. Lets patients estimate travel time. Paste a Google Maps link or coordinates."}>
          <div className="flex gap-2">
            <input value={pinText} onChange={(e) => setPinText(e.target.value)} placeholder="12.9716, 77.5946" className={cx("field min-w-0 flex-1", pinBad && "ring-2 ring-danger/40")} />
            <button type="button" onClick={hereNow} disabled={locating} className="btn btn-ghost btn-sm shrink-0" title="Use this device's location: only when you're at the facility">{locating ? <Spinner /> : "I'm here"}</button>
          </div>
          {pin && <a href={`https://www.google.com/maps?q=${pin.lat},${pin.lng}`} target="_blank" rel="noreferrer" className="mt-1 inline-block text-xs font-semibold text-brand">Check the pin on a map</a>}
        </Field>
        <Field label="Reception or admin phone" hint="Not your own number"><input value={f.reception_phone} onChange={set("reception_phone")} type="tel" className="field" /></Field>
        <Field label="Reception or admin email" hint="At least one of phone or email"><input value={f.reception_email} onChange={set("reception_email")} type="email" className="field" /></Field>
      </div>
      {recheck && (
        <p className="rounded-xl bg-[#fffbeb] px-3 py-2 text-sm text-warn">
          {facilityChanged ? "A new name, address or licence detail is checked again by our team, and the facility's reception confirms you again." : "We'll send the new reception contact a link to confirm you work there."}
          {w.bookable && " Until then patients can't book you here. Bookings already made are kept."}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onDone} className="btn btn-ghost"><X className="size-4" /> Cancel</button>
        <button disabled={save.isPending} className="btn btn-primary">{save.isPending ? <Spinner className="text-white" /> : recheck ? "Save and send for checking" : "Save"}</button>
      </div>
    </form>
  );
}

// ---------------------------------------------------------------- schedule and fee

type Rule = { weekday: number; start_time: string; end_time: string };

function ScheduleEditor({ w, editable }: { w: Workplace; editable: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [fee, setFee] = useState<string | number>(w.practice.fee || "");
  const [slot, setSlot] = useState(SLOTS.includes(w.practice.slot_minutes) ? w.practice.slot_minutes : 15);
  const [rules, setRules] = useState<Rule[]>(w.practice.rules.length ? w.practice.rules : [{ weekday: 0, start_time: "10:00", end_time: "13:00" }]);
  const save = useMutation({
    mutationFn: () => put(`/api/doctor/practices/${w.practice.id}/schedule`, { rules, slot_minutes: slot, fee: Number(fee) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: KEY }); toast(`Hours and fee saved for ${w.clinic.name}`); },
    onError: (e) => toast(err(e), "err"),
  });
  const set = (i: number, patch: Partial<Rule>) => setRules((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div className="rounded-2xl border border-line bg-white p-6">
      <div className="flex items-center gap-3"><div className="font-bold">{w.clinic.name}</div>{w.practice.fee > 0 && w.practice.rules.length > 0 && <span className="eyebrow ml-auto flex items-center gap-1 text-brand"><Check className="size-3.5" /> Saved</span>}</div>
      <fieldset disabled={!editable} className="mt-4 space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Consultation fee (₹)"><input value={fee} onChange={(e) => setFee(e.target.value)} type="number" min={1} className="field num" /></Field>
          <Field label="Time per patient"><select value={slot} onChange={(e) => setSlot(Number(e.target.value))} className="field">{SLOTS.map((m) => <option key={m} value={m}>{m} minutes</option>)}</select></Field>
        </div>
        <div className="space-y-2">
          <span className="label">Weekly sessions (24-hour time)</span>
          {rules.map((r, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <select value={r.weekday} onChange={(e) => set(i, { weekday: Number(e.target.value) })} className="field h-10 w-28">{DAYS.map((d, n) => <option key={d} value={n}>{d}</option>)}</select>
              <input type="time" value={r.start_time} onChange={(e) => set(i, { start_time: e.target.value })} className="field num h-10 w-36" aria-label="Start" />
              <span className="text-ink-3">to</span>
              <input type="time" value={r.end_time} onChange={(e) => set(i, { end_time: e.target.value })} className="field num h-10 w-36" aria-label="End" />
              {rules.length > 1 && <button type="button" onClick={() => setRules((rs) => rs.filter((_, j) => j !== i))} className="text-ink-3 hover:text-danger" aria-label="Remove"><X className="size-4" /></button>}
            </div>
          ))}
          <button type="button" onClick={() => setRules((rs) => [...rs, { ...rs[rs.length - 1], weekday: Math.min(6, rs[rs.length - 1].weekday + 1) }])} className="btn btn-ghost btn-sm"><Plus className="size-4" /> Add session</button>
        </div>
        <div className="flex justify-end"><button type="button" onClick={() => save.mutate()} disabled={save.isPending || !fee} className="btn btn-primary">{save.isPending ? <Spinner className="text-white" /> : "Save hours and fee"}</button></div>
      </fieldset>
    </div>
  );
}

function SubmitSection({ s }: { s: Onboarding }) {
  const [agree, setAgree] = useState(false);
  const submit = useSave(() => post<Onboarding>("/api/doctor/onboarding/submit"), "Sent for review");
  if (!["draft", "needs_info", "rejected"].includes(s.profile.status) && !s.workplaces.some((w) => w.status === "needs_info")) return null;
  return (
    <section className="rounded-2xl border border-line bg-white p-6">
      <Head title={s.profile.status === "draft" ? "Submit for review" : "Send for review again"} sub="We aim to review within 24 hours." />
      {s.missing.length ? <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-ink-2">{s.missing.map((m) => <li key={m}>{m}</li>)}</ul> : <p className="mt-4 text-sm text-brand-800">Everything&apos;s in place.</p>}
      <label className="mt-4 flex items-start gap-2 text-sm text-ink-2"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-1" /> <span>I confirm these details are true and agree to the DocConnect <a href="/legal/doctor-terms" target="_blank" rel="noopener" className="font-semibold text-brand underline underline-offset-2">doctor terms</a> and <a href="/legal/privacy" target="_blank" rel="noopener" className="font-semibold text-brand underline underline-offset-2">privacy notice</a>.</span></label>
      <div className="mt-4 flex justify-end"><button onClick={() => submit.mutate(undefined)} disabled={!agree || submit.isPending || s.missing.length > 0} className="btn btn-primary h-12 px-7">{submit.isPending ? <Spinner className="text-white" /> : <>Submit <ArrowRight className="size-4" /></>}</button></div>
    </section>
  );
}
