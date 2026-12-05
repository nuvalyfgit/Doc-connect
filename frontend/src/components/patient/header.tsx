"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { LogOut, Menu, X } from "lucide-react";
import { Avatar, cx, Logo } from "@/components/ui";
import { LEGAL_PAGES } from "@/components/legal";
import { activeNav, withNext } from "@/lib/nav";
import { useLogout, useMe } from "@/lib/session";
import { InboxBell } from "./inbox";

const NAV = [
  { href: "/doctors", label: "Find doctors", signedIn: false },
  { href: "/doctors?mode=video", label: "Video consult", signedIn: false },
  { href: "/appointments", label: "My visits", signedIn: false },
  { href: "/family", label: "Family", signedIn: true },
];

function NavLinks({ current, signedIn }: { current: string | null; signedIn: boolean }) {
  return (
    <>
      {NAV.filter((n) => signedIn || !n.signedIn).map((n) => (
        <Link
          key={n.href}
          href={n.href}
          aria-current={current === n.href ? "page" : undefined}
          className={cx(
            "rounded-full px-3.5 py-2 text-sm font-semibold transition-colors",
            current === n.href ? "bg-mint-100 text-brand-700" : "text-ink-2 hover:text-ink",
          )}
        >
          {n.label}
        </Link>
      ))}
    </>
  );
}

/**
 * "Sign in" and "Get started", pointing back at the current page: a patient who opens a
 * doctor, picks a slot and then uses the header to sign in lands back on that doctor,
 * not on the home page (product review 2.8). The auth pages themselves don't count.
 */
function AuthLinks({ path, query }: { path: string; query: string }) {
  const here = ["/", "/login", "/signup"].includes(path) ? null : path + (query ? `?${query}` : "");
  return (
    <>
      <Link href={withNext("/login", here)} className="btn btn-ghost btn-sm">Sign in</Link>
      <Link href={withNext("/signup", here)} className="btn btn-primary btn-sm">Get started</Link>
    </>
  );
}

function AuthLinksHere({ path }: { path: string }) {
  const params = useSearchParams();
  return <AuthLinks path={path} query={params.toString()} />;
}

/** Reads ?mode=, which needs a Suspense boundary of its own in a layout. */
function NavWithMode({ path, signedIn }: { path: string; signedIn: boolean }) {
  const params = useSearchParams();
  return <NavLinks current={activeNav(path, params.get("mode"))} signedIn={signedIn} />;
}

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
          <Suspense fallback={<NavLinks current={activeNav(path, null)} signedIn={!!me} />}>
            <NavWithMode path={path} signedIn={!!me} />
          </Suspense>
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
            <Suspense fallback={<AuthLinks path={path} query="" />}>
              <AuthLinksHere path={path} />
            </Suspense>
          )}
        </div>
        <div className="ml-auto md:hidden">{me && <InboxBell />}</div>
        <button className="md:hidden" onClick={() => setOpen(!open)} aria-label="Menu">
          {open ? <X /> : <Menu />}
        </button>
      </div>
      {open && (
        <div className="border-t border-line bg-white px-4 py-3 md:hidden">
          {NAV.filter((n) => me || !n.signedIn).map((n) => (
            <Link key={n.href} href={n.href} onClick={() => setOpen(false)} className="block py-2.5 font-semibold">
              {n.label}
            </Link>
          ))}
          <div className="mt-2 flex gap-2">
            {me ? (
              <button onClick={logout} className="btn btn-ghost btn-sm">Sign out</button>
            ) : (
              <Suspense fallback={<AuthLinks path={path} query="" />}>
                <AuthLinksHere path={path} />
              </Suspense>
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
      <div className="mx-auto flex max-w-7xl flex-wrap gap-x-5 gap-y-1 px-4 pb-6 text-xs text-ink-3 sm:px-6">
        {LEGAL_PAGES.map((p) => (
          <Link key={p.href} href={p.href} className="hover:text-brand">{p.label}</Link>
        ))}
      </div>
      <div aria-hidden className="display pointer-events-none -mb-[0.2em] select-none whitespace-nowrap px-2 text-center text-[22vw] font-extrabold leading-none text-mint-100">
        nuvalyf
      </div>
    </footer>
  );
}
