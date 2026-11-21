"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { LogOut, Menu, X } from "lucide-react";
import { Avatar, cx, Logo } from "@/components/ui";
import { useLogout, useMe } from "@/lib/session";
import { InboxBell } from "./inbox";

const NAV = [
  { href: "/doctors", label: "Find doctors" },
  { href: "/doctors?mode=video", label: "Video consult" },
  { href: "/appointments", label: "My visits" },
];

export function PatientHeader() {
  const path = usePathname();
  const { data: me } = useMe("patient");
  const logout = useLogout("patient");
  const [open, setOpen] = useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-line/70 bg-white/85 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-4 sm:px-6">
        <Logo />
        <nav className="hidden items-center gap-1 md:flex">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className={cx(
                "rounded-full px-3.5 py-2 text-sm font-semibold transition-colors",
                path === n.href.split("?")[0] ? "bg-mint-100 text-brand-700" : "text-ink-2 hover:text-ink",
              )}
            >
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto hidden items-center gap-3 md:flex">
          <Link href="/doctor/login" className="text-sm font-semibold text-ink-3 hover:text-ink">
            For doctors
          </Link>
          {me ? (
            <div className="flex items-center gap-2">
              <InboxBell />
              <Link href="/appointments" className="flex items-center gap-2 rounded-full py-1 pl-1 pr-3 hover:bg-mint-50">
                <Avatar name={me.full_name} size={32} />
                <span className="text-sm font-semibold">{me.full_name.split(" ")[0]}</span>
              </Link>
              <button onClick={logout} className="grid size-9 place-items-center rounded-full text-ink-3 hover:bg-mint-50 hover:text-ink" aria-label="Sign out">
                <LogOut className="size-4" />
              </button>
            </div>
          ) : (
            <>
              <Link href="/login" className="btn btn-ghost btn-sm">Sign in</Link>
              <Link href="/signup" className="btn btn-primary btn-sm">Get started</Link>
            </>
          )}
        </div>
        <div className="ml-auto md:hidden">{me && <InboxBell />}</div>
        <button className="md:hidden" onClick={() => setOpen(!open)} aria-label="Menu">
          {open ? <X /> : <Menu />}
        </button>
      </div>
      {open && (
        <div className="border-t border-line bg-white px-4 py-3 md:hidden">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} onClick={() => setOpen(false)} className="block py-2.5 font-semibold">
              {n.label}
            </Link>
          ))}
          <div className="mt-2 flex gap-2">
            {me ? (
              <button onClick={logout} className="btn btn-ghost btn-sm">Sign out</button>
            ) : (
              <>
                <Link href="/login" className="btn btn-ghost btn-sm">Sign in</Link>
                <Link href="/signup" className="btn btn-primary btn-sm">Get started</Link>
              </>
            )}
            <Link href="/doctor/login" className="btn btn-ghost btn-sm">For doctors</Link>
          </div>
        </div>
      )}
    </header>
  );
}

export function PatientFooter() {
  return (
    <footer className="relative mt-24 overflow-hidden border-t border-line bg-white">
      <div className="mx-auto grid max-w-7xl gap-10 px-4 pb-6 pt-14 sm:px-6 md:grid-cols-4">
        <div className="md:col-span-2">
          <Logo />
          <p className="mt-4 max-w-sm text-sm text-ink-3">
            Verified doctors, in person or on video, with a queue you can actually see. Built in India, for Indian clinics.
          </p>
        </div>
        <div className="text-sm">
          <div className="eyebrow mb-3 text-ink-3">Patients</div>
          <Link href="/doctors" className="block py-1 text-ink-2 hover:text-brand">Find a doctor</Link>
          <Link href="/doctors?mode=video" className="block py-1 text-ink-2 hover:text-brand">Video consult</Link>
          <Link href="/appointments" className="block py-1 text-ink-2 hover:text-brand">My visits</Link>
        </div>
        <div className="text-sm">
          <div className="eyebrow mb-3 text-ink-3">Doctors & clinics</div>
          <Link href="/doctor/join" className="block py-1 text-ink-2 hover:text-brand">Join as a doctor</Link>
          <Link href="/doctor/login" className="block py-1 text-ink-2 hover:text-brand">Doctor sign in</Link>
          <Link href="/admin/login" className="block py-1 text-ink-2 hover:text-brand">Clinic dashboard</Link>
        </div>
      </div>
      <div aria-hidden className="display pointer-events-none -mb-[0.2em] select-none whitespace-nowrap px-2 text-center text-[22vw] font-extrabold leading-none text-mint-100">
        nuvalyf
      </div>
    </footer>
  );
}
