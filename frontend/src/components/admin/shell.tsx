"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { Building2, CalendarCheck2, KeyRound, LayoutGrid, LogOut, ScrollText, ShieldCheck, SlidersHorizontal, Users } from "lucide-react";
import { cx, Logo, PageLoader } from "@/components/ui";
import { api } from "@/lib/api";
import { useLogout, useMe } from "@/lib/session";
import type { Clinic, User } from "@/lib/types";

export type AdminMe = {
  user: User;
  clinic: Clinic | null;
  is_super: boolean;
  /** Whether this admin must use a second factor, and whether they have set one up. */
  mfa?: { required: boolean; enrolled: boolean };
};
export const useAdmin = () => useQuery({ queryKey: ["admin-me"], queryFn: () => api<AdminMe>("/api/admin/me") });

const NAV = [
  { href: "/admin", label: "Overview", icon: LayoutGrid },
  { href: "/admin/bookings", label: "Bookings", icon: CalendarCheck2 },
  { href: "/admin/doctors", label: "Doctors", icon: ShieldCheck },
  { href: "/admin/clinics", label: "Clinics", icon: Building2 },
  { href: "/admin/patients", label: "Patients", icon: Users },
  { href: "/admin/audit", label: "Audit", icon: ScrollText },
];

// Platform-wide, so a clinic admin gets a 403 from the API. Hidden rather than shown
// and then refused.
const SUPER_NAV = [{ href: "/admin/settings", label: "Settings", icon: SlidersHorizontal }];
// Everyone's own second factor and recovery codes.
const SECURITY_PATH = "/admin/security";
const SECURITY_NAV = [{ href: SECURITY_PATH, label: "Security", icon: KeyRound }];

export function AdminShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { data: me } = useMe("admin", { required: true });
  const { data: admin } = useAdmin();
  const logout = useLogout("admin");
  // An admin who must use a second factor and has not set one up can reach nothing
  // but the setup screen: the API refuses everything else (SEC-01). Sending them there
  // up front beats rendering a page whose every request comes back 403.
  const mustEnrol = Boolean(admin?.mfa?.required && !admin.mfa.enrolled);
  useEffect(() => {
    if (mustEnrol && path !== SECURITY_PATH) router.replace(SECURITY_PATH);
  }, [mustEnrol, path, router]);
  const nav = mustEnrol ? [] : [...NAV, ...(admin?.is_super ? SUPER_NAV : []), ...SECURITY_NAV];

  return (
    <div className="min-h-dvh" data-panel={admin?.is_super ? "platform" : undefined}>
      <header className="sticky top-0 z-40 border-b border-line bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-[1400px] items-center gap-6 px-4 sm:px-6">
          <Logo href="/admin" />
          <span className="eyebrow hidden rounded-full bg-ink px-2.5 py-1 !text-[10px] text-lime sm:inline">{admin?.is_super ? "Platform admin" : "Clinic"}</span>
          <nav className="scrollbar-none -mb-px hidden flex-1 items-center gap-1 overflow-x-auto md:flex">
            {nav.map((n) => {
              const active = n.href === "/admin" ? path === "/admin" : path.startsWith(n.href);
              return (
                <Link key={n.href} href={n.href} className={cx("flex h-16 shrink-0 items-center gap-2 border-b-2 px-3 text-sm font-semibold", active ? "border-brand text-ink" : "border-transparent text-ink-3 hover:text-ink")}>
                  <n.icon className="size-4" /> {n.label}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <div className="hidden text-right text-sm leading-tight sm:block">
              <div className="font-bold">{me?.full_name}</div>
              <div className="text-xs text-ink-3">{admin?.clinic?.name ?? "All clinics"}</div>
            </div>
            <button onClick={logout} className="grid size-9 place-items-center rounded-full border border-line text-ink-3 hover:border-brand hover:text-ink" aria-label="Sign out"><LogOut className="size-4" /></button>
          </div>
        </div>
        <nav className="scrollbar-none flex gap-1 overflow-x-auto px-3 md:hidden">
          {nav.map((n) => (
            <Link key={n.href} href={n.href} className={cx("shrink-0 rounded-full px-3 py-1.5 text-sm font-semibold", (n.href === "/admin" ? path === "/admin" : path.startsWith(n.href)) ? "bg-ink text-white" : "text-ink-3")}>{n.label}</Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-[1400px] px-4 py-8 sm:px-6">{me && admin && (!mustEnrol || path === SECURITY_PATH) ? children : <PageLoader />}</main>
    </div>
  );
}

export function AdminTitle({ title, sub, actions }: { title: string; sub?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="display text-4xl font-extrabold sm:text-5xl">{title}</h1>
        {sub && <p className="mt-1 text-ink-3">{sub}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-xl border border-line">
      <table className="w-full min-w-[720px] text-left text-sm">
        <thead className="bg-mint-50">
          <tr>{head.map((h) => <th key={h} className="eyebrow px-4 py-3 font-normal text-ink-3">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  );
}
