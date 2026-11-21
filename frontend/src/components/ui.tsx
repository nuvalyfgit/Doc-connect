"use client";

import clsx from "clsx";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import { initials, pad2, STATUS_LABEL } from "@/lib/format";
import { Loader2 } from "lucide-react";

export const cx = clsx;

/** NuvaLyf brand mark + the DocConnect product name.
 *  Two logo files: dark "Nuva" text for light backgrounds, the original white text for dark ones. */
export function Logo({ dark = false, href = "/", compact = false }: { dark?: boolean; href?: string; compact?: boolean }) {
  return (
    <Link href={href} className="group inline-flex shrink-0 items-center gap-2.5" aria-label="NuvaLyf DocConnect home">
      <Image
        src={dark ? "/brand/nuvalyf-on-dark.png" : "/brand/nuvalyf-on-light.png"}
        alt="NuvaLyf"
        width={319}
        height={93}
        priority
        className="h-8 w-auto"
      />
      {!compact && (
        <>
          <span className={cx("h-6 w-px", dark ? "bg-white/25" : "bg-line")} aria-hidden />
          <span className={cx("display text-[1.05rem] font-bold leading-none", dark ? "text-white" : "text-ink")}>
            Doc<span className={dark ? "text-lime" : "text-brand"}>Connect</span>
          </span>
        </>
      )}
    </Link>
  );
}

/** Deterministic green-family avatar from initials. No stock photos, ever. */
export function Avatar({ name, size = 48, className }: { name: string; size?: number; className?: string }) {
  const palettes = [
    ["#0b7a78", "#ffffff"],
    ["#ccfbf1", "#115e59"],
    ["#22303a", "#99f6e4"],
    ["#99f6e4", "#115e59"],
    ["#18181b", "#ffffff"],
  ];
  const h = [...name].reduce((a, c) => a + c.charCodeAt(0), 0);
  const [bg, fg] = palettes[h % palettes.length];
  const shape = h % 3;
  return (
    <span
      className={cx("relative inline-grid shrink-0 place-items-center overflow-hidden font-display font-bold", className)}
      style={{ width: size, height: size, background: bg, color: fg, borderRadius: shape === 0 ? "50%" : shape === 1 ? size * 0.32 : `${size * 0.5}px ${size * 0.5}px ${size * 0.5}px ${size * 0.12}px`, fontSize: size * 0.36 }}
      aria-hidden
    >
      {initials(name)}
    </span>
  );
}

const STATUS_STYLE: Record<string, string> = {
  confirmed: "bg-mint-100 text-brand-700",
  checked_in: "bg-brand text-white",
  in_consult: "bg-ink text-lime",
  completed: "bg-white text-ink-2 ring-1 ring-line",
  cancelled: "bg-white text-ink-3 ring-1 ring-line line-through",
  no_show: "bg-[#fef2f2] text-danger",
  pending: "bg-[#fffbeb] text-warn",
  verified: "bg-mint-100 text-brand-700",
  rejected: "bg-[#fef2f2] text-danger",
  onboarding: "bg-white text-ink-3 ring-1 ring-line",
};

export function StatusPill({ status, label }: { status: string; label?: string }) {
  return (
    <span className={cx("inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-[11px] font-bold uppercase tracking-wide", STATUS_STYLE[status] ?? "bg-mint-100")}>
      {status === "in_consult" && <span className="size-1.5 animate-pulse rounded-full bg-lime" />}
      {label ?? STATUS_LABEL[status] ?? status}
    </span>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("size-5 animate-spin text-brand", className)} />;
}

export function PageLoader() {
  return (
    <div className="grid min-h-[40vh] place-items-center">
      <EcgLine className="h-10 w-40 text-brand" />
    </div>
  );
}

export function EcgLine({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 300 60" className={className} fill="none" aria-hidden>
      <path
        d="M0 30 H80 L92 30 L100 8 L112 52 L122 18 L130 30 H170 L178 24 L186 30 H300"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray="600"
        className="animate-ecg"
      />
    </svg>
  );
}

/** Split-flap style number: each digit flips in when it changes. */
export function FlapNumber({ value, digits = 2, className, tone = "dark" }: { value: number | null; digits?: number; className?: string; tone?: "dark" | "light" }) {
  const text = value === null ? "-".repeat(digits) : String(value).padStart(digits, "0");
  return (
    <span className={cx("inline-flex gap-1.5 [perspective:400px]", className)}>
      {[...text].map((ch, i) => (
        <span
          key={`${i}-${ch}`}
          className={cx(
            "relative grid animate-flip place-items-center rounded-[0.18em] px-[0.12em] font-mono font-bold leading-none",
            tone === "dark" ? "bg-brand-900 text-lime" : "bg-white text-ink ring-1 ring-line",
          )}
          style={{ animationDelay: `${i * 70}ms` }}
        >
          <span className="relative z-10 py-[0.12em]">{ch}</span>
          <span className={cx("absolute inset-x-0 top-1/2 h-px", tone === "dark" ? "bg-black/50" : "bg-line")} />
        </span>
      ))}
    </span>
  );
}

export function Token({ n, className }: { n: number; className?: string }) {
  return <span className={cx("num font-bold", className)}>{n >= 100 ? `W${n - 100}` : pad2(n)}</span>;
}

export function Empty({ title, body, action }: { title: string; body?: string; action?: React.ReactNode }) {
  return (
    <div className="card dot-grid flex flex-col items-center px-6 py-14 text-center">
      <div className="display text-2xl font-bold">{title}</div>
      {body && <p className="mt-2 max-w-sm text-sm text-ink-3">{body}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Stars({ value, size = 14 }: { value: number; size?: number }) {
  return (
    <span className="inline-flex gap-0.5" aria-label={`${value} out of 5`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <svg key={i} viewBox="0 0 20 20" width={size} height={size} className={i <= Math.round(value) ? "text-brand" : "text-mint-200"} fill="currentColor">
          <path d="M10 1.5l2.6 5.6 6 .7-4.5 4.1 1.2 6-5.3-3-5.3 3 1.2-6L1.4 7.8l6-.7z" />
        </svg>
      ))}
    </span>
  );
}

/** Live clock that re-renders every `ms`; used by countdowns. */
export function useNow(ms = 30_000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-ink-3">{hint}</span>}
    </label>
  );
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-brand-900/40 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <div className="w-full max-w-lg animate-rise rounded-xl bg-white p-6 shadow-lift" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal aria-label={title}>
        <div className="display mb-4 text-2xl font-bold">{title}</div>
        {children}
      </div>
    </div>
  );
}
