"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Building2, Search, Video } from "lucide-react";
import { AdminTitle, Table } from "@/components/admin/shell";
import { cx, PageLoader, StatusPill, Token } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { dayLabel, rupees, STATUS_LABEL, time12 } from "@/lib/format";
import type { Appointment } from "@/lib/types";

export default function Bookings() {
  const [scope, setScope] = useState("today");
  const [status, setStatus] = useState("");
  const [mode, setMode] = useState("");
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["admin-appts", scope, status, mode, term],
    queryFn: () => api<Appointment[]>(`/api/admin/appointments${qs({ scope, status, mode, q: term })}`),
    refetchInterval: scope === "today" ? 20_000 : false,
  });

  return (
    <>
      <AdminTitle title="Bookings" sub={data ? `${data.length} shown` : undefined} />
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="flex rounded-full border border-line p-1">
          {["today", "upcoming", "past", "all"].map((s) => (
            <button key={s} onClick={() => setScope(s)} className={cx("rounded-full px-4 py-1.5 text-sm font-bold capitalize", scope === s ? "bg-ink text-white" : "text-ink-2")}>{s}</button>
          ))}
        </div>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="h-10 rounded-full border border-line bg-white px-4 text-sm font-semibold">
          <option value="">Any status</option>
          {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select value={mode} onChange={(e) => setMode(e.target.value)} className="h-10 rounded-full border border-line bg-white px-4 text-sm font-semibold">
          <option value="">Clinic + video</option>
          <option value="in_clinic">In clinic</option>
          <option value="video">Video</option>
        </select>
        <form onSubmit={(e) => { e.preventDefault(); setTerm(q); }} className="ml-auto flex h-10 items-center gap-2 rounded-full border border-line px-4">
          <Search className="size-4 text-ink-3" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Patient name or DC- code" className="w-56 bg-transparent text-sm outline-none" />
        </form>
      </div>
      {isLoading ? (
        <PageLoader />
      ) : (
        <Table head={["Token", "Patient", "Doctor", "When", "Where", "Fee", "Status"]}>
          {data?.map((a) => (
            <tr key={a.id} className="hover:bg-mint-50/60">
              <td className="px-4 py-3"><Token n={a.token_no} className="text-brand" /></td>
              <td className="px-4 py-3">
                <div className="font-bold">{a.patient.name}</div>
                <div className="num text-xs text-ink-3">{a.code}{a.source === "walk_in" ? " · walk-in" : ""}</div>
              </td>
              <td className="px-4 py-3">
                <div className="font-semibold">{a.doctor?.name}</div>
                <div className="text-xs text-ink-3">{a.doctor?.specialty}</div>
              </td>
              <td className="px-4 py-3 whitespace-nowrap">
                <div className="font-semibold">{dayLabel(a.visit_date)}</div>
                <div className="num text-xs text-ink-3">{a.start_at ? time12(a.start_at) : "—"}</div>
              </td>
              <td className="px-4 py-3">
                <span className="flex items-center gap-1.5 text-ink-2">{a.mode === "video" ? <><Video className="size-4" /> Video</> : <><Building2 className="size-4" /> {a.clinic?.locality}</>}</span>
              </td>
              <td className="num px-4 py-3 font-semibold">{rupees(a.fee)}</td>
              <td className="px-4 py-3"><StatusPill status={a.status} /></td>
            </tr>
          ))}
          {!data?.length && <tr><td colSpan={7} className="px-4 py-14 text-center text-ink-3">No bookings match.</td></tr>}
        </Table>
      )}
    </>
  );
}
