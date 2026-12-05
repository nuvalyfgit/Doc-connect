"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ExternalLink, Phone, Search } from "lucide-react";
import { AdminTitle, useAdmin } from "@/components/admin/shell";
import { useToast } from "@/components/providers";
import { Avatar, cx, Empty, Modal, PageLoader, StatusPill } from "@/components/ui";
import { api, ApiError, post, qs } from "@/lib/api";
import { dayLabel, rupees } from "@/lib/format";
import type { Doc, Doctor, Workplace } from "@/lib/types";

type Row = Doctor & {
  queues: string[]; system: string | null; register: string; lookup_url: string; degree: string; profile_status: string | null;
  profile_note: string | null; registry_result: string | null; registry_checked_at: string | null; digilocker_unavailable: boolean;
  decided_by: number | null; appeal_note: string | null; waiting_hours: number | null; upcoming_bookings: number;
  rohini_lookup: string; documents: Doc[]; workplaces: Workplace[];
};
const TABS = [["review", "To review"], ["needs_docs", "Needs documents"], ["appeals", "Appeals"], ["recheck", "Yearly re-check"],
  ["verified", "Verified"], ["rejected", "Rejected"], ["suspended", "Suspended"], ["onboarding", "Signing up"]];
const DOC_LABEL: Record<string, string> = { gov_id: "Government ID", photo: "Photo", digilocker_cert: "DigiLocker certificate", state_cert: "State certificate",
  degree_cert: "Degree certificate", facility_cert: "Facility certificate", letterhead: "Hospital letterhead" };
const KIND: Record<string, string> = { private_hospital: "Private hospital", public_hospital: "Government hospital", clinic: "Clinic" };

type Act = { kind: "profile" | "facility"; id: number; action: string; title: string; needs: "message" | "phone" | "registry" };

function DoctorsAdmin() {
  const params = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const { data: admin } = useAdmin();
  const [queue, setQueue] = useState(params.get("queue") ?? "review");
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [act, setAct] = useState<Act | null>(null);
  const [text, setText] = useState("");
  const [registry, setRegistry] = useState("found");
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["admin-doctors", queue, term], queryFn: () => api<Row[]>(`/api/admin/doctors${qs({ queue, q: term })}`) });
  const run = useMutation({
    mutationFn: (a: Act) => {
      const path = a.kind === "profile" ? `/api/admin/doctors/${a.id}/profile` : `/api/admin/workplaces/${a.id}`;
      const body = a.needs === "registry" ? { action: a.action, registry_result: registry, registry_note: text } : a.needs === "phone" ? { action: a.action, phone: text } : { action: a.action, message: text };
      return post(path, body);
    },
    onSuccess: () => { toast("Done. The doctor has been told."); setAct(null); setText(""); qc.invalidateQueries({ queryKey: ["admin-doctors"] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Failed", "err"),
  });
  const open = (a: Act) => { setAct(a); setText(""); setRegistry("found"); };
  const quick = (a: Act) => run.mutate(a);

  return (
    <>
      <AdminTitle title="Doctor verification" sub="Three gates: the doctor's registration, the facility, and the facility confirming the doctor. Target: 24 hours." />
      <div className="mb-6 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap rounded-full border border-line p-1">
          {TABS.map(([v, l]) => <button key={v} onClick={() => setQueue(v)} className={cx("rounded-full px-3.5 py-1.5 text-sm font-bold", queue === v ? "bg-ink text-white" : "text-ink-2")}>{l}</button>)}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); setTerm(q); }} className="ml-auto flex h-10 items-center gap-2 rounded-full border border-line px-4">
          <Search className="size-4 text-ink-3" /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or registration no." className="w-52 bg-transparent text-sm outline-none" />
        </form>
      </div>

      {/* A failed request used to fall through to "Nothing here", which hid real errors
          behind what looks like an empty queue. */}
      {isLoading ? <PageLoader /> : error ? (
        <Empty
          title="Couldn't load doctors"
          body={error instanceof ApiError ? error.message : "The server didn't answer. Check your connection and try again."}
          action={<button onClick={() => refetch()} className="btn btn-primary btn-sm">Try again</button>}
        />
      ) : !data?.length ? (
        <Empty
          title="Nothing here"
          body={queue === "review" ? "Doctors waiting on their own documents are under Needs documents. Those approved but waiting for their facility to confirm them are under Verified, and doctors who haven't submitted yet are under Signing up." : undefined}
        />
      ) : (
        <div className="space-y-5">
          {data.map((d) => {
            const docs = d.documents;
            const appeal = d.queues.includes("appeals");
            const ownAppeal = appeal && d.decided_by === admin?.user.id;
            return (
              <article key={d.id} className="rounded-2xl border border-line bg-white p-6">
                <div className="flex flex-wrap items-start gap-4">
                  <Avatar name={d.name} size={52} />
                  <div className="min-w-0 flex-1">
                    <div className="display text-2xl font-bold">{d.name}</div>
                    <div className="text-sm text-ink-3">{d.specialty.name} · {d.title} · {d.experience_years} yrs · {[d.email, d.phone].filter(Boolean).join(" · ")}</div>
                  </div>
                  <div className="text-right text-xs text-ink-3">
                    <StatusPill status={d.verification_status === "verified" ? "verified" : d.verification_status === "pending" ? "pending" : d.verification_status === "onboarding" ? "onboarding" : "rejected"} label={d.verification_status === "verified" ? "Verified badge" : undefined} />
                    {d.waiting_hours !== null && <div className={cx("mt-1", d.waiting_hours > 24 && "font-bold text-danger")}>Waiting {d.waiting_hours} h</div>}
                  </div>
                </div>

                <div className="mt-5 rounded-2xl bg-mint-50 p-4">
                  <div className="flex flex-wrap items-center gap-2"><b>I. Profile</b><StatusPill status={d.profile_status === "verified" ? "verified" : d.profile_status === "rejected" || d.profile_status === "suspended" ? "rejected" : "pending"} label={d.profile_status ?? "draft"} /></div>
                  <div className="mt-2 grid gap-3 text-sm sm:grid-cols-2">
                    <div><span className="eyebrow text-ink-3">{d.register}</span><div className="num text-lg font-bold">{d.registration_no}</div><div className="text-xs text-ink-3">{d.council}</div>
                      <a href={d.lookup_url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-brand">Search the central register <ExternalLink className="size-3" /></a></div>
                    <div className="text-xs text-ink-2">
                      {d.registry_result && <div>Last check: <b>{d.registry_result}</b>{d.registry_checked_at ? `, ${dayLabel(d.registry_checked_at)}` : ""}</div>}
                      {d.digilocker_unavailable && <div>Council not on DigiLocker: compare the state certificate and {d.degree} degree side by side.</div>}
                      {d.profile_note && <div className="mt-1">Message to doctor: {d.profile_note}</div>}
                      {appeal && <div className="mt-1 font-semibold text-warn">Appeal: {d.appeal_note}{ownAppeal ? " (you rejected this, so another admin must decide)" : ""}</div>}
                      {d.upcoming_bookings > 0 && <div className="mt-1 font-semibold text-danger">{d.upcoming_bookings} upcoming bookings need follow-up</div>}
                    </div>
                  </div>
                  {docs.length > 0 && (
                    <div className="mt-3 grid gap-2 sm:grid-cols-3">
                      {docs.map((x) => (
                        <a key={x.id} href={x.url ?? "#"} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-xl border border-line bg-white text-xs">
                          {x.content_type.startsWith("image/") ? <img src={x.url ?? ""} alt="" className="h-28 w-full object-cover" /> : <div className="grid h-28 place-items-center text-ink-3">PDF</div>}
                          <div className="px-2 py-1.5 font-semibold">{DOC_LABEL[x.kind] ?? x.kind}</div>
                        </a>
                      ))}
                    </div>
                  )}
                  {admin?.is_super && !ownAppeal && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {d.profile_status !== "verified" && d.profile_status !== "suspended" && <button onClick={() => open({ kind: "profile", id: d.id, action: "approve", title: "Approve profile", needs: "registry" })} className="btn btn-primary btn-sm">Approve</button>}
                      {["in_review", "rejected"].includes(d.profile_status ?? "") && <button onClick={() => open({ kind: "profile", id: d.id, action: "request_docs", title: "Request the DigiLocker certificate", needs: "message" })} className="btn btn-ghost btn-sm">Not on central register: request documents</button>}
                      {d.profile_status !== "rejected" && d.profile_status !== "suspended" && <button onClick={() => open({ kind: "profile", id: d.id, action: "reject", title: "Reject profile", needs: "message" })} className="btn btn-ghost btn-sm text-danger">Reject</button>}
                      {d.queues.includes("recheck") && <button onClick={() => quick({ kind: "profile", id: d.id, action: "recheck_ok", title: "", needs: "message" })} className="btn btn-ghost btn-sm">Re-checked: still on register</button>}
                      {d.profile_status === "verified" && <button onClick={() => open({ kind: "profile", id: d.id, action: "suspend", title: "Suspend doctor", needs: "message" })} className="btn btn-ghost btn-sm text-danger">Suspend</button>}
                      {d.profile_status === "suspended" && <button onClick={() => quick({ kind: "profile", id: d.id, action: "reinstate", title: "", needs: "message" })} className="btn btn-ghost btn-sm">Start a new review</button>}
                    </div>
                  )}
                </div>

                {d.workplaces.map((w) => (
                  <div key={w.id} className="mt-3 rounded-2xl border border-line p-4 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <b>{w.clinic.name}</b><span className="text-ink-3">{KIND[w.kind]}</span>
                      <span className="ml-auto text-xs">II <StatusPill status={w.status === "verified" ? "verified" : w.status === "rejected" ? "rejected" : "pending"} label={w.status} /> III <StatusPill status={w.confirm_status === "approved" ? "verified" : ["declined", "expired"].includes(w.confirm_status) ? "rejected" : "pending"} label={w.confirm_status} /></span>
                    </div>
                    <div className="mt-1 text-xs text-ink-3">{w.clinic.address}, {w.district}, {w.state} {w.pincode} · reception {[w.reception_phone, w.reception_email].filter(Boolean).join(" · ")} · {rupees(w.practice.fee)}, {w.practice.rules.length} sessions</div>
                    {w.contact_is_doctors && (
                      <div className="mt-2 rounded-lg bg-[#fef2f2] px-3 py-2 text-xs font-semibold text-danger">
                        The reception contact is the doctor&apos;s own phone or email, so the doctor may have confirmed themselves. Check with the facility directly before approving.
                      </div>
                    )}
                    <div className="mt-1 text-xs text-ink-2">
                      {w.ogd_hospital_id ? "Picked from the OGD hospital list: no facility check needed." : w.rohini_id ? <>ROHINI ID <b className="num">{w.rohini_id}</b> · <a href={d.rohini_lookup} target="_blank" rel="noreferrer" className="font-semibold text-brand">look it up</a></> : "Certificate review."}
                      {w.documents.map((x) => <a key={x.id} href={x.url ?? "#"} target="_blank" rel="noreferrer" className="ml-2 font-semibold text-brand">{DOC_LABEL[x.kind]}</a>)}
                    </div>
                    {admin?.is_super && (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {w.status !== "verified" && <button onClick={() => quick({ kind: "facility", id: w.id, action: "approve", title: "", needs: "message" })} className="btn btn-primary btn-sm">Facility checked</button>}
                        {w.status !== "verified" && <button onClick={() => open({ kind: "facility", id: w.id, action: "request_docs", title: "Request a facility document", needs: "message" })} className="btn btn-ghost btn-sm">Request document</button>}
                        {w.status !== "rejected" && <button onClick={() => open({ kind: "facility", id: w.id, action: "reject", title: "Reject facility", needs: "message" })} className="btn btn-ghost btn-sm text-danger">Reject</button>}
                        {w.confirm_status !== "approved" && <button onClick={() => open({ kind: "facility", id: w.id, action: "confirm_by_phone", title: "Confirmed by phone", needs: "phone" })} className="btn btn-ghost btn-sm"><Phone className="size-3.5" /> Confirmed by phone</button>}
                      </div>
                    )}
                  </div>
                ))}
              </article>
            );
          })}
        </div>
      )}

      <Modal open={!!act} onClose={() => setAct(null)} title={act?.title ?? ""}>
        {act?.needs === "registry" && (
          <div className="mb-3 space-y-2 text-sm">
            <p className="text-ink-2">What did you check?</p>
            {[["found", "Found on the central register"], ["certificate", "Valid certificate (DigiLocker stamp or QR checked, or state certificate and degree reviewed)"]].map(([v, l]) => (
              <label key={v} className="flex items-start gap-2"><input type="radio" checked={registry === v} onChange={() => setRegistry(v)} className="mt-1" /> {l}</label>
            ))}
          </div>
        )}
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={act?.needs === "phone" ? 1 : 3} maxLength={400} className="field h-auto py-3"
          placeholder={act?.needs === "phone" ? "Number you called (from ROHINI, OGD or the certificate)" : act?.needs === "registry" ? "Note (optional)" : act?.action === "request_docs" && act.kind === "profile" ? "Leave empty to send the standard DigiLocker request" : "Message the doctor will see"} />
        <div className="mt-4 flex justify-end gap-2">
          <button onClick={() => setAct(null)} className="btn btn-ghost">Cancel</button>
          <button onClick={() => act && run.mutate(act)} disabled={run.isPending} className="btn btn-primary">Confirm</button>
        </div>
      </Modal>
    </>
  );
}

export default function Page() {
  return <Suspense fallback={<PageLoader />}><DoctorsAdmin /></Suspense>;
}
