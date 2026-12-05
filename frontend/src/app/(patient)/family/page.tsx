"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Pencil, Plus, Trash2 } from "lucide-react";
import { useToast } from "@/components/providers";
import { ageOf, FamilyMemberForm, RELATION_LABEL } from "@/components/patient/family";
import { Avatar, Empty, Modal, PageLoader } from "@/components/ui";
import { api, ApiError, del } from "@/lib/api";
import { useMe } from "@/lib/session";
import type { Profile } from "@/lib/types";

/** Family members a patient books for: children, parents, a spouse (product review 2.7). */
export default function Family() {
  const { data: me } = useMe("patient", { required: true });
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading, error } = useQuery({
    queryKey: ["profiles"],
    queryFn: () => api<Profile[]>("/api/patient/profiles"),
    enabled: !!me,
  });
  const [editing, setEditing] = useState<Profile | "new" | null>(null);
  const remove = useMutation({
    mutationFn: (p: Profile) => del(`/api/patient/profiles/${p.id}`),
    onSuccess: (_, p) => {
      toast(`${p.name} removed`);
      qc.invalidateQueries({ queryKey: ["profiles"] });
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't remove", "err"),
  });

  const members = [...(data ?? [])].sort((a, b) => (a.relation === "self" ? -1 : b.relation === "self" ? 1 : a.id - b.id));
  const full = (data?.length ?? 0) >= 8;

  return (
    <div className="mx-auto max-w-3xl px-4 pt-10 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="eyebrow text-brand">One account, the whole family</div>
          <h1 className="display mt-2 text-5xl font-extrabold sm:text-4xl">Family</h1>
          <p className="mt-2 max-w-lg text-sm text-ink-3">
            Add your children, parents or spouse, then pick who a visit is for when you book. Up to 8 people.
          </p>
        </div>
        <button onClick={() => setEditing("new")} disabled={full} className="btn btn-primary">
          <Plus className="size-4" /> Add a family member
        </button>
      </div>

      <div className="mt-8">
        {isLoading || !me ? (
          <PageLoader />
        ) : error ? (
          <Empty title="Couldn't load your family" body={error instanceof ApiError ? error.message : "Please try again."} />
        ) : !members.length ? (
          <Empty title="No one here yet" />
        ) : (
          <ul className="divide-y divide-line rounded-xl border border-line bg-white">
            {members.map((p) => {
              const age = ageOf(p.date_of_birth);
              return (
                <li key={p.id} className="flex items-center gap-4 p-5">
                  <Avatar name={p.name} size={44} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-bold">{p.name}</div>
                    <div className="text-sm text-ink-3">
                      {[RELATION_LABEL[p.relation] ?? p.relation, age !== null ? `${age} yrs` : null, p.gender].filter(Boolean).join(" · ")}
                    </div>
                  </div>
                  <button onClick={() => setEditing(p)} className="btn btn-ghost btn-sm" aria-label={`Edit ${p.name}`}>
                    <Pencil className="size-3.5" /> Edit
                  </button>
                  {p.relation !== "self" && (
                    <button
                      onClick={() => window.confirm(`Remove ${p.name} from your family?`) && remove.mutate(p)}
                      className="btn btn-ghost btn-sm text-danger"
                      aria-label={`Remove ${p.name}`}
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {full && <p className="mt-3 text-sm text-ink-3">You&apos;ve added the most family members an account can hold (8).</p>}
      </div>

      <Link href="/doctors" className="btn btn-ghost mt-8">Book a doctor <ArrowRight className="size-4" /></Link>

      <Modal open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "Add a family member" : "Edit details"}>
        {editing !== null && (
          <FamilyMemberForm
            initial={editing === "new" ? undefined : editing}
            onCancel={() => setEditing(null)}
            onSaved={(p) => {
              toast(editing === "new" ? `${p.name} added` : "Saved");
              setEditing(null);
            }}
          />
        )}
      </Modal>
    </div>
  );
}
