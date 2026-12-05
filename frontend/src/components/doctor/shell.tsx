"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { CalendarDays, ClipboardList, ConciergeBell, LogOut, QrCode, Radio, UserRound, Video } from "lucide-react";
import { Avatar, cx, Logo, PageLoader } from "@/components/ui";
import { useLogout, useMe } from "@/lib/session";
import { InboxBell } from "@/components/patient/inbox";

const NAV = [
  { href: "/doctor", label: "Live queue", icon: Radio },
  { href: "/doctor/appointments", label: "Appointments", icon: ClipboardList },
  { href: "/doctor/schedule", label: "Schedule", icon: CalendarDays },
  { href: "/doctor/video", label: "Video consults", icon: Video },
  { href: "/doctor/desk", label: "Front desk", icon: ConciergeBell },
  { href: "/doctor/tools", label: "Clinic tools", icon: QrCode },
  { href: "/doctor/profile", label: "Profile", icon: UserRound },
];

export function DoctorShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { data: me, isLoading } = useMe("doctor", { required: true });
  const logout = useLogout("doctor");
  const router = useRouter();
  // Until an admin verifies them, doctors work through the sign-up steps instead.
  const notLive = !!me && me.verification_status !== "verified";
  useEffect(() => {
    if (notLive) router.replace("/doctor/onboarding");
  }, [notLive, router]);

  return (
    <div className="min-h-dvh bg-mint-50 lg:grid lg:grid-cols-[248px_1fr]">
      <aside className="dc-sidebar sticky top-0 z-30 flex flex-col bg-brand-900 text-white lg:h-dvh">
        {/* The full logo is wider than the 248px desktop sidebar once the bell sits beside
            it, so it used to slide under the bell (product review 3.4). The sidebar shows
            the compact mark with the product name beneath; the mobile top bar has room
            for the full logo. */}
        <div className="flex items-center justify-between gap-3 px-5 py-5">
          <div className="min-w-0">
            <span className="lg:hidden"><Logo dark href="/doctor" /></span>
            <span className="hidden lg:block"><Logo dark href="/doctor" compact /></span>
            <div className="eyebrow mt-1.5 hidden !text-[9px] text-white/50 lg:block">DocConnect · for doctors</div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span className="eyebrow rounded-full bg-white/10 px-2 py-1 !text-[9px] text-lime lg:hidden">Doctor</span>
            {me && !notLive && <InboxBell portal="doctor" dark align="left" />}
          </div>
        </div>
        <nav className="scrollbar-none flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:pb-0">
          {NAV.map((n) => {
            const active = n.href === "/doctor" ? path === "/doctor" : path.startsWith(n.href);
            return (
              <Link key={n.href} href={n.href} className={cx("flex shrink-0 items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition", active ? "bg-lime text-brand-900" : "text-white/70 hover:bg-white/[0.06] hover:text-white")}>
                <n.icon className="size-4" /> {n.label}
                {n.href === "/doctor" && <span className={cx("ml-auto hidden size-1.5 rounded-full lg:block", active ? "bg-brand-900" : "animate-pulse bg-lime")} />}
              </Link>
            );
          })}
        </nav>
        {me && (
          <div className="mt-auto hidden border-t border-white/10 p-4 lg:block">
            <div className="flex items-center gap-3">
              <Avatar name={me.full_name} size={38} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-bold">{me.full_name}</div>
                <div className={cx("eyebrow !text-[9px]", me.verification_status === "verified" ? "text-lime" : "text-[#fcd34d]")}>{me.verification_status === "verified" ? "Verified · live" : "Pending verification"}</div>
              </div>
              <button onClick={logout} className="grid size-8 place-items-center rounded-lg text-white/60 hover:bg-white/10 hover:text-white" aria-label="Sign out"><LogOut className="size-4" /></button>
            </div>
          </div>
        )}
      </aside>
      <main className="min-w-0">
        {isLoading || !me || notLive ? <PageLoader /> : children}
      </main>
    </div>
  );
}

export function DoctorPage({ title, eyebrow, actions, children }: { title: React.ReactNode; eyebrow?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          {eyebrow && <div className="eyebrow text-brand">{eyebrow}</div>}
          <h1 className="display mt-1.5 text-4xl font-extrabold sm:text-5xl">{title}</h1>
        </div>
        {actions}
      </div>
      {children}
    </div>
  );
}
