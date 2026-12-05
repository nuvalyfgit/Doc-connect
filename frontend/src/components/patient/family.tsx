"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Spinner } from "@/components/ui";
import { ApiError, post, put } from "@/lib/api";
import { todayIso } from "@/lib/format";
import type { Profile } from "@/lib/types";

export const RELATIONS = [
  ["child", "Child"],
  ["spouse", "Spouse"],
  ["parent", "Parent"],
  ["sibling", "Sibling"],
  ["other", "Other"],
] as const;

export const RELATION_LABEL: Record<string, string> = { self: "You", ...Object.fromEntries(RELATIONS) };

/** Age in whole years from an ISO date, or null. */
export function ageOf(dob: string | null, today = todayIso()): number | null {
  if (!dob) return null;
  const [y, m, d] = dob.split("-").map(Number);
  const [ty, tm, td] = today.split("-").map(Number);
  return ty - y - (tm < m || (tm === m && td < d) ? 1 : 0);
}

/**
 * Add or edit a family member (product review 2.7). Used on the Family page and from the
 * booking form, so a parent can add a child without leaving the slot they picked.
 */
export function FamilyMemberForm({
  initial,
  onSaved,
  onCancel,
}: {
  initial?: Profile;
  onSaved: (p: Profile) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const isSelf = initial?.relation === "self";
  const [name, setName] = useState(initial?.name ?? "");
  const [relation, setRelation] = useState(initial?.relation ?? "child");
  const [gender, setGender] = useState(initial?.gender ?? "");
  const [dob, setDob] = useState(initial?.date_of_birth ?? "");
  const [err, setErr] = useState("");

  const save = useMutation({
    mutationFn: () => {
      const body = { name, relation, gender: gender || null, date_of_birth: dob || null };
      return initial ? put<Profile>(`/api/patient/profiles/${initial.id}`, body) : post<Profile>("/api/patient/profiles", body);
    },
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["profiles"] });
      onSaved(p);
    },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Couldn't save. Please try again."),
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setErr("");
        save.mutate();
      }}
      className="space-y-4"
    >
      <label className="block">
        <span className="label">Full name</span>
        <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={120} autoFocus className="field h-11" />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        {!isSelf && (
          <label className="block">
            <span className="label">Relation to you</span>
            <select value={relation} onChange={(e) => setRelation(e.target.value)} className="field h-11">
              {RELATIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
        )}
        <label className="block">
          <span className="label">Gender <span className="font-normal text-ink-3">(optional)</span></span>
          <select value={gender} onChange={(e) => setGender(e.target.value)} className="field h-11">
            <option value="">Prefer not to say</option>
            <option value="female">Female</option>
            <option value="male">Male</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label className="block">
          <span className="label">Date of birth <span className="font-normal text-ink-3">(helps the doctor)</span></span>
          <input type="date" value={dob} onChange={(e) => setDob(e.target.value)} max={todayIso()} min="1900-01-01" className="field h-11" />
        </label>
      </div>
      {relation === "child" && !isSelf && (
        <p className="text-xs text-ink-3">
          By adding a child you confirm you are their parent or lawful guardian and consent to their details being used to
          book their care.
        </p>
      )}
      {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className="btn btn-ghost">Cancel</button>
        <button disabled={save.isPending} className="btn btn-primary min-w-28">
          {save.isPending ? <Spinner className="text-white" /> : initial ? "Save" : "Add"}
        </button>
      </div>
    </form>
  );
}
