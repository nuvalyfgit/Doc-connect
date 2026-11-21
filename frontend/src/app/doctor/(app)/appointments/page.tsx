"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Building2, FileText, Video } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { cx, Empty, PageLoader, StatusPill, Token } from "@/components/ui";
import { api } from "@/lib/api";
import { dayLabel, rupees, time12 } from "@/lib/format";
import type { Appointment } from "@/lib/types";

const SCOPES = [
  { v: "today", l: "Today" },
  { v: "upcoming", l: "Upcoming" },
  { v: "past", l: "Past" },
] as const;

export default function DoctorAppointments() {
  const [scope, setScope] = useState<(typeof SCOPES)[number]["v"]>("upcoming");
  const { data, isLoading } = useQuery({ queryKey: ["doctor-appts", scope], queryFn: () => api<Appointment[]>(`/api/doctor/appointments?scope=${scope}`) });

  const groups: Record<string, Appointment[]> = {};
  for (const a of data ?? []) (groups[a.visit_date] ??= []).push(a);

  return (
    <DoctorPage
      title="Appointments"
      actions={
        <div className="flex rounded-full border border-line bg-white p-1">
          {SCOPES.map((s) => (
            <button key={s.v} onClick={() => setScope(s.v)} className={cx("rounded-full px-4 py-2 text-sm font-bold", scope === s.v ? "bg-ink text-white" : "text-ink-2")}>{s.l}</button>
          ))}
        </div>
      }
    >
      {isLoading ? (
        <PageLoader />
      ) : !data?.length ? (
        <Empty title="Nothing here" body="Bookings show up as soon as patients pick a slot." />
      ) : (
        <div className="space-y-8">
          {Object.entries(groups).map(([day, list]) => (
            <section key={day}>
              <div className="mb-3 flex items-baseline gap-3">
                <h2 className="display text-2xl font-bold">{dayLabel(day)}</h2>
                <span className="num text-sm text-ink-3">{list.length} visits</span>
              </div>
              <div className="overflow-hidden rounded-xl border border-line bg-white">
                {list.map((a) => (
                  <Link key={a.id} href={`/doctor/appointments/${a.id}`} className="grid grid-cols-[auto_1fr_auto] items-center gap-4 border-b border-line px-5 py-3.5 last:border-0 hover:bg-mint-50">
                    <Token n={a.token_no} className="w-10 text-lg text-brand" />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 font-bold">
                        <span className="truncate">{a.patient.name}</span>
                        {a.has_prescription && <FileText className="size-3.5 text-brand" />}
                      </div>
                      <div className="flex items-center gap-2 truncate text-xs text-ink-3">
                        {a.mode === "video" ? <Video className="size-3.5" /> : <Building2 className="size-3.5" />}
                        <span className="num">{a.start_at ? time12(a.start_at) : "Walk-in"}</span>
                        {a.reason && <span className="truncate">· {a.reason}</span>}
                      </div>
                    </div>
                    <div className="flex items-center gap-4">
                      <span className="num hidden text-sm font-semibold text-ink-2 sm:block">{rupees(a.fee)}</span>
                      <StatusPill status={a.status} />
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </DoctorPage>
  );
}
