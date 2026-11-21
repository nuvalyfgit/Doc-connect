"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Search } from "lucide-react";
import { AdminTitle, Table } from "@/components/admin/shell";
import { Avatar, PageLoader } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { dayLabel } from "@/lib/format";

type P = { id: number; name: string; relation: string; phone: string | null; email: string | null; walk_in: boolean; visits: number; last_visit: string | null };

export default function Patients() {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["admin-patients", term], queryFn: () => api<P[]>(`/api/admin/patients${qs({ q: term })}`) });

  return (
    <>
      <AdminTitle
        title="Patients"
        sub="Everyone with at least one visit"
        actions={
          <form onSubmit={(e) => { e.preventDefault(); setTerm(q); }} className="flex h-10 items-center gap-2 rounded-full border border-line px-4">
            <Search className="size-4 text-ink-3" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name" className="w-56 bg-transparent text-sm outline-none" />
          </form>
        }
      />
      {isLoading ? <PageLoader /> : (
        <Table head={["Patient", "Contact", "Type", "Visits", "Last visit"]}>
          {data?.map((p) => (
            <tr key={p.id} className="hover:bg-mint-50/60">
              <td className="px-4 py-3">
                <div className="flex items-center gap-3">
                  <Avatar name={p.name} size={34} />
                  <div>
                    <div className="font-bold">{p.name}</div>
                    {p.relation !== "self" && <div className="text-xs capitalize text-ink-3">{p.relation} on a family account</div>}
                  </div>
                </div>
              </td>
              <td className="px-4 py-3 text-ink-2"><div className="num">{p.phone ?? "—"}</div><div className="text-xs text-ink-3">{p.email}</div></td>
              <td className="px-4 py-3">{p.walk_in ? <span className="chip bg-ink text-white">Walk-in</span> : <span className="chip">App</span>}</td>
              <td className="num px-4 py-3 font-bold">{p.visits}</td>
              <td className="px-4 py-3">{p.last_visit ? dayLabel(p.last_visit) : "—"}</td>
            </tr>
          ))}
          {!data?.length && <tr><td colSpan={5} className="px-4 py-14 text-center text-ink-3">No patients found.</td></tr>}
        </Table>
      )}
    </>
  );
}
