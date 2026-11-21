"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { MapPin, Pencil, Phone, Plus } from "lucide-react";
import { AdminTitle, useAdmin } from "@/components/admin/shell";
import { useToast } from "@/components/providers";
import { cx, Modal, PageLoader } from "@/components/ui";
import { api, ApiError, patch, post } from "@/lib/api";
import type { Clinic } from "@/lib/types";

export default function Clinics() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: admin } = useAdmin();
  const { data, isLoading } = useQuery({ queryKey: ["admin-clinics"], queryFn: () => api<Clinic[]>("/api/admin/clinics") });
  const [edit, setEdit] = useState<Clinic | "new" | null>(null);

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => (edit === "new" ? post("/api/admin/clinics", body) : patch(`/api/admin/clinics/${(edit as Clinic).id}`, body)),
    onSuccess: () => { toast(edit === "new" ? "Clinic created" : "Clinic updated"); setEdit(null); qc.invalidateQueries({ queryKey: ["admin-clinics"] }); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Failed", "err"),
  });

  const current = edit && edit !== "new" ? edit : null;

  return (
    <>
      <AdminTitle title="Clinics" sub={`${data?.length ?? 0} locations`} actions={admin?.is_super && <button onClick={() => setEdit("new")} className="btn btn-primary"><Plus className="size-4" /> New clinic</button>} />
      {isLoading ? <PageLoader /> : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {data?.map((c, i) => (
            <article key={c.id} className={cx("group relative flex min-h-56 flex-col justify-between rounded-xl border p-6 transition hover:-translate-y-0.5", i % 4 === 0 ? "border-line bg-brand text-white" : "border-line bg-white hover:border-brand")}>
              <div className="flex items-start justify-between">
                <span className={cx("eyebrow", i % 4 === 0 ? "text-lime" : "text-brand")}>{c.city}</span>
                <button onClick={() => setEdit(c)} className={cx("grid size-9 place-items-center rounded-full opacity-0 transition group-hover:opacity-100", i % 4 === 0 ? "bg-white/15" : "bg-mint-50")} aria-label="Edit"><Pencil className="size-4" /></button>
              </div>
              <div>
                <h3 className="display text-3xl font-bold leading-tight">{c.name}</h3>
                <div className={cx("mt-3 space-y-1 text-sm", i % 4 === 0 ? "text-white/75" : "text-ink-2")}>
                  <div className="flex items-center gap-2"><MapPin className="size-4" /> {c.address}, {c.locality}</div>
                  {c.phone && <div className="flex items-center gap-2"><Phone className="size-4" /> <span className="num">{c.phone}</span></div>}
                </div>
                <div className="mt-5 flex items-center gap-3">
                  <span className={cx("num rounded-full px-3 py-1 text-sm font-bold", i % 4 === 0 ? "bg-white text-brand-800" : "bg-mint-100 text-brand-700")}>{c.doctor_count ?? 0} doctors</span>
                  {!c.is_active && <span className="text-sm font-bold text-danger">Inactive</span>}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit === "new" ? "New clinic" : `Edit ${current?.name ?? ""}`}>
        <form
          key={current?.id ?? "new"}
          onSubmit={(e) => {
            e.preventDefault();
            const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
            save.mutate({ ...f, is_active: f.is_active === "on" });
          }}
          className="space-y-3"
        >
          <label className="block"><span className="label">Name</span><input name="name" required minLength={2} defaultValue={current?.name} className="field" /></label>
          <label className="block"><span className="label">Address</span><input name="address" required defaultValue={current?.address} className="field" /></label>
          <div className="grid grid-cols-2 gap-3">
            <label className="block"><span className="label">Locality</span><input name="locality" required defaultValue={current?.locality} className="field" /></label>
            <label className="block"><span className="label">City</span><input name="city" required defaultValue={current?.city} className="field" /></label>
          </div>
          <label className="block"><span className="label">Phone</span><input name="phone" defaultValue={current?.phone ?? ""} className="field num" /></label>
          <label className="flex items-center gap-2 text-sm font-semibold"><input name="is_active" type="checkbox" defaultChecked={current?.is_active ?? true} className="size-4 accent-[var(--color-brand)]" /> Accepting bookings</label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEdit(null)} className="btn btn-ghost">Cancel</button>
            <button className="btn btn-primary">Save</button>
          </div>
        </form>
      </Modal>
    </>
  );
}
