"use client";

import Link from "next/link";
import { useEffect } from "react";
import { Logo } from "@/components/ui";

// Task P5-04. Catches a render error anywhere below the root layout, so a failure in one
// page shows this instead of Next's blank white error screen. The root layout (header,
// fonts, providers) stays mounted.

export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    // Hook for error tracking (task P1-17). Never log the message to the console in
    // production: it can contain patient data from the failing component's props.
    if (process.env.NODE_ENV !== "production") console.error(error);
  }, [error]);

  return (
    <main className="grid min-h-[70dvh] place-items-center px-4 py-16">
      <div className="w-full max-w-md text-center">
        <div className="mb-8 flex justify-center">
          <Logo />
        </div>
        <div className="card px-8 py-10">
          <p className="text-lg font-bold text-ink">Something went wrong on this page</p>
          <p className="mt-2 text-sm text-ink-2">
            It&apos;s our fault, not yours. Your bookings and details are safe. Try again, and if it
            keeps happening, go back home.
          </p>
          {error.digest && (
            // The digest matches the server log entry, so support can find the cause
            // without the user having to describe what they saw.
            <p className="mt-4 font-mono text-xs text-ink-3">Reference: {error.digest}</p>
          )}
        </div>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <button type="button" onClick={reset} className="btn btn-primary">
            Try again
          </button>
          <Link href="/" className="btn btn-ghost">
            Go home
          </Link>
        </div>
      </div>
    </main>
  );
}
