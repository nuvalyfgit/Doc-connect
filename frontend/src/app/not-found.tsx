import Link from "next/link";
import { Logo } from "@/components/ui";

// Task P5-04 — promoted to a release blocker. Without an App Router not-found page,
// Next 15 falls back to its pages-router error document while prerendering /404 and the
// production build fails outright ("<Html> should not be imported outside of
// pages/_document"), so nothing could be deployed.

export const metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center bg-mint-50 px-4 py-16">
      <div className="w-full max-w-md text-center">
        <div className="mb-8 flex justify-center">
          <Logo />
        </div>

        <div className="ticket mx-auto max-w-sm px-8 py-10">
          <p className="font-mono text-xs font-semibold uppercase tracking-[0.2em] text-ink-3">Token</p>
          <p className="mt-1 font-mono text-6xl font-extrabold tracking-tight text-brand">404</p>
          <p className="mt-6 text-lg font-bold text-ink">This page isn&apos;t in the queue</p>
          <p className="mt-2 text-sm text-ink-2">
            The link may be old, or the page may have moved. Nothing you booked is affected.
          </p>
        </div>

        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/" className="btn btn-primary">
            Go home
          </Link>
          <Link href="/doctors" className="btn btn-ghost">
            Find a doctor
          </Link>
          <Link href="/appointments" className="btn btn-ghost">
            My visits
          </Link>
        </div>
      </div>
    </main>
  );
}
