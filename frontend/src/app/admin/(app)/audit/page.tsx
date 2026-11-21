"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AdminTitle, Table, useAdmin } from "@/components/admin/shell";
import { Empty, PageLoader } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { dayLabel, time12 } from "@/lib/format";

type Audit = {
  entries: { id: number; at: string; actor: string; action: string; entity: string; entity_id: string | null; detail: Record<string, unknown>; ip: string | null }[];
  outbox: { counts: Record<string, number>; problems: { id: number; event: string; status: string; attempts: number; last_error: string | null; created_at: string }[] };
};

export default function AuditPage() {
  const { data: admin } = useAdmin();
  const [entity, setEntity] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["admin-audit", entity],
    queryFn: () => api<Audit>(`/api/admin/audit${qs({ entity })}`),
    enabled: !!admin?.is_super,
    refetchInterval: 30_000,
  });
  if (admin && !admin.is_super) return <Empty title="Platform admins only" />;
  if (isLoading || !data) return <PageLoader />;
  const c = data.outbox.counts;

  return (
    <>
      <AdminTitle title="Audit log" sub="Who read or changed clinical and account data. Entries can't be edited or deleted." />
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[["Delivered", c.sent ?? 0], ["Waiting to send", c.pending ?? 0], ["Skipped", c.skipped ?? 0], ["Failed for good", c.dead ?? 0]].map(([l, v]) => (
          <div key={l} className="rounded-xl border border-line bg-white px-4 py-3">
            <div className="eyebrow text-ink-3">{l}</div>
            <div className={`num mt-1 text-2xl font-bold ${l === "Failed for good" && Number(v) > 0 ? "text-danger" : ""}`}>{v}</div>
          </div>
        ))}
      </div>
      <p className="-mt-3 mb-6 text-xs text-ink-3">EMR sync events. &quot;Skipped&quot; means the EMR isn&apos;t connected yet or the patient hasn&apos;t agreed to sharing.</p>
      {data.outbox.problems.length > 0 && (
        <div className="mb-6 rounded-xl border border-[#fecaca] bg-[#fef2f2] p-4 text-sm">
          <div className="eyebrow mb-2 text-danger">Delivery problems</div>
          {data.outbox.problems.map((p) => (
            <div key={p.id} className="text-ink-2">{p.event} · {p.status} after {p.attempts} tries · {p.last_error}</div>
          ))}
        </div>
      )}

      <div className="mb-4 flex rounded-full border border-line p-1 sm:w-fit">
        {[["", "All"], ["appointment", "Visits"], ["doctor", "Doctors"], ["practice", "Clinic days"], ["user", "Consents"]].map(([v, l]) => (
          <button key={v} onClick={() => setEntity(v)} className={`rounded-full px-4 py-1.5 text-sm font-bold ${entity === v ? "bg-ink text-white" : "text-ink-2"}`}>{l}</button>
        ))}
      </div>
      {data.entries.length ? (
        <Table head={["When", "Who", "Action", "Record", "Details", "IP"]}>
          {data.entries.map((e) => (
            <tr key={e.id} className="align-top">
              <td className="whitespace-nowrap px-4 py-2.5 text-xs text-ink-3">{dayLabel(e.at)}, {time12(e.at)}</td>
              <td className="px-4 py-2.5 font-semibold">{e.actor}</td>
              <td className="num px-4 py-2.5 text-xs">{e.action}</td>
              <td className="num px-4 py-2.5 text-xs text-ink-2">{e.entity} #{e.entity_id}</td>
              <td className="px-4 py-2.5 text-xs text-ink-3">{Object.entries(e.detail).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k}: ${String(v)}`).join(" · ")}</td>
              <td className="num px-4 py-2.5 text-xs text-ink-3">{e.ip}</td>
            </tr>
          ))}
        </Table>
      ) : <Empty title="Nothing logged yet" />}
    </>
  );
}
