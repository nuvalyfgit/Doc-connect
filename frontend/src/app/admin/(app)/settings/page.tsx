"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Info, Lock } from "lucide-react";
import { AdminTitle, useAdmin } from "@/components/admin/shell";
import { useToast } from "@/components/providers";
import { cx, PageLoader } from "@/components/ui";
import { api, ApiError, put } from "@/lib/api";

type Setting = {
  key: string;
  label: string;
  description: string;
  kind: "percent" | "int";
  unit: string;
  value: number;
  default: number;
  min: number;
  max: number;
  active: boolean;
  inactive_reason: string | null;
  updated_at: string | null;
};

export default function PlatformSettings() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: admin } = useAdmin();
  const { data, isLoading } = useQuery({
    queryKey: ["admin-settings"],
    queryFn: () => api<{ settings: Setting[] }>("/api/admin/settings"),
    // A clinic admin gets a 403 here by design; no point retrying it.
    retry: false,
    enabled: admin?.is_super === true,
  });

  const save = useMutation({
    mutationFn: ({ key, value }: { key: string; value: number }) => put(`/api/admin/settings/${key}`, { value }),
    onSuccess: (_r, { key }) => {
      const s = data?.settings.find((x) => x.key === key);
      toast(`${s?.label ?? "Setting"} saved`);
      qc.invalidateQueries({ queryKey: ["admin-settings"] });
      // The doctor-facing commission figure comes from the same value.
      qc.invalidateQueries({ queryKey: ["admin-overview"] });
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Could not save", "err"),
  });

  if (admin && !admin.is_super) {
    return (
      <>
        <AdminTitle title="Platform settings" />
        <p className="flex items-center gap-2 rounded-xl border border-line bg-mint-50 p-6 text-ink-2">
          <Lock className="size-4 shrink-0" /> These are platform-wide settings. Only a platform admin can
          see or change them.
        </p>
      </>
    );
  }

  return (
    <>
      <AdminTitle
        title="Platform settings"
        sub="Business settings you can change without a deploy. Every change is recorded in the audit log."
      />
      {isLoading || !data ? (
        <PageLoader />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.settings.map((s) => (
            <SettingCard
              key={s.key}
              setting={s}
              saving={save.isPending && save.variables?.key === s.key}
              onSave={(value) => save.mutate({ key: s.key, value })}
            />
          ))}
        </div>
      )}
    </>
  );
}

function SettingCard({
  setting: s,
  saving,
  onSave,
}: {
  setting: Setting;
  saving: boolean;
  onSave: (value: number) => void;
}) {
  const [draft, setDraft] = useState(String(s.value));
  // Re-sync after a save, or after somebody else changed it in another tab.
  useEffect(() => setDraft(String(s.value)), [s.value]);

  const parsed = Number(draft);
  const valid = draft.trim() !== "" && Number.isInteger(parsed) && parsed >= s.min && parsed <= s.max;
  const changed = valid && parsed !== s.value;

  return (
    <article
      className={cx(
        "flex flex-col justify-between rounded-xl border p-6",
        s.active ? "border-line bg-white" : "border-dashed border-line bg-mint-50/40",
      )}
    >
      <div>
        <div className="flex items-start justify-between gap-3">
          <h2 className="display text-2xl font-bold leading-tight">{s.label}</h2>
          {!s.active && <span className="eyebrow shrink-0 text-ink-3">Not in use yet</span>}
        </div>
        <p className="mt-2 text-sm text-ink-2">{s.description}</p>
        {s.inactive_reason && (
          <p className="mt-3 flex items-start gap-2 rounded-lg bg-white px-3 py-2 text-sm text-ink-3">
            <Info className="mt-0.5 size-4 shrink-0" /> {s.inactive_reason}
          </p>
        )}
      </div>

      <form
        className="mt-6"
        onSubmit={(e) => {
          e.preventDefault();
          if (changed) onSave(parsed);
        }}
      >
        <div className="flex items-end gap-3">
          <label className="block">
            <span className="label">Value</span>
            <div className="flex items-center gap-2">
              <input
                type="number"
                inputMode="numeric"
                min={s.min}
                max={s.max}
                step={1}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                aria-label={s.label}
                aria-describedby={`${s.key}-range`}
                className="field num w-28"
              />
              {s.unit && <span className="font-bold text-ink-2">{s.unit}</span>}
            </div>
          </label>
          <button type="submit" disabled={!changed || saving} className="btn btn-primary">
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
        <p id={`${s.key}-range`} className="mt-2 text-xs text-ink-3">
          {s.min}–{s.max}
          {s.unit ? ` ${s.unit}` : ""} · default <span className="num">{s.default}</span>
          {s.updated_at ? (
            <> · changed {new Date(s.updated_at).toLocaleDateString("en-IN", { dateStyle: "medium" })}</>
          ) : (
            <> · never changed</>
          )}
        </p>
        {draft.trim() !== "" && !valid && (
          <p className="mt-2 text-xs font-semibold text-danger">
            Enter a whole number between {s.min} and {s.max}.
          </p>
        )}
      </form>
    </article>
  );
}
