"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Ban, Bell, CalendarPlus, Clock3, DoorOpen, FileText, ShieldCheck, Star } from "lucide-react";
import { cx } from "@/components/ui";
import { api, post } from "@/lib/api";
import { dayLabel, time12 } from "@/lib/format";
import type { Inbox } from "@/lib/types";

const ICON: Record<string, typeof Bell> = { delay: Clock3, closed: Ban, cancelled: Ban, slot_open: CalendarPlus, checked_in: DoorOpen, arrived: DoorOpen, booking: CalendarPlus, reminder: Clock3, prescription: FileText, review: Star, verified: ShieldCheck, back: Bell };

export function InboxBell({ portal = "patient", dark = false, align = "right" }: { portal?: "patient" | "doctor"; dark?: boolean; align?: "left" | "right" } = {}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { data } = useQuery({ queryKey: ["inbox", portal], queryFn: () => api<Inbox>(`/api/${portal}/notifications`), refetchInterval: 30_000 });
  const read = useMutation({ mutationFn: () => post(`/api/${portal}/notifications/read`), onSuccess: () => qc.invalidateQueries({ queryKey: ["inbox", portal] }) });

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const toggle = () => {
    setOpen((o) => !o);
    if (!open && data?.unread) read.mutate();
  };

  return (
    <div ref={ref} className="relative">
      <button onClick={toggle} className={cx("relative grid size-9 place-items-center rounded-full", dark ? "text-white/70 hover:bg-white/10 hover:text-white" : "text-ink-2 hover:bg-mint-50 hover:text-ink")} aria-label={`Notifications${data?.unread ? `, ${data.unread} unread` : ""}`}>
        <Bell className={cx("size-[18px]", "")} />
        {!!data?.unread && <span className="num absolute -right-0.5 -top-0.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-brand px-1 text-[10px] font-bold text-white ring-2 ring-white">{data.unread}</span>}
      </button>
      {open && (
        <div className={cx("absolute top-12 z-50 text-ink", align === "left" ? "left-0" : "right-0", " w-[22rem] max-w-[calc(100vw-2rem)] animate-rise overflow-hidden rounded-xl border border-line bg-white shadow-lift")}>
          <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
            <span className="display text-lg font-bold">Updates</span>
            <span className="eyebrow text-ink-3">{portal === "doctor" ? "Your clinic" : "WhatsApp soon"}</span>
          </div>
          <ul className="max-h-[26rem] divide-y divide-line overflow-y-auto">
            {data?.items.length ? data.items.map((n) => {
              const Icon = ICON[n.kind] ?? Bell;
              const body = (
                <div className={cx("flex gap-3 px-5 py-3.5 transition hover:bg-mint-50", !n.read && "bg-mint-50/60")}>
                  <span className={cx("mt-0.5 grid size-8 shrink-0 place-items-center rounded-xl", n.kind === "slot_open" ? "bg-brand text-white" : n.kind === "closed" || n.kind === "cancelled" ? "bg-[#fef2f2] text-danger" : "bg-mint-100 text-brand")}>
                    <Icon className="size-4" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-sm font-bold leading-snug">{n.title}</div>
                    {n.body && <div className="mt-0.5 text-[13px] text-ink-2">{n.body}</div>}
                    <div className="mt-1 text-[11px] text-ink-3">{dayLabel(n.created_at)}, {time12(n.created_at)}</div>
                  </div>
                </div>
              );
              return <li key={n.id}>{n.link ? <Link href={n.link} onClick={() => setOpen(false)}>{body}</Link> : body}</li>;
            }) : <li className="px-5 py-10 text-center text-sm text-ink-3">Nothing yet. Delays, closures and freed-up slots show up here.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
