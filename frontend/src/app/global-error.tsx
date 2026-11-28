"use client";

import "./globals.css";

// Task P5-04. The last line of defence: catches errors thrown by the root layout itself,
// which error.tsx cannot (it renders inside that layout). It replaces the whole document,
// so it brings its own <html> and <body> and depends on nothing that might be what broke.

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body className="min-h-dvh bg-white">
        <main className="grid min-h-dvh place-items-center px-4 py-16">
          <div className="w-full max-w-md text-center">
            <p className="text-2xl font-extrabold text-ink">DocConnect is having trouble</p>
            <p className="mt-3 text-sm text-ink-2">
              Your bookings and details are safe. Please try again in a moment.
            </p>
            {error.digest && <p className="mt-4 font-mono text-xs text-ink-3">Reference: {error.digest}</p>}
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <button type="button" onClick={reset} className="btn btn-primary">
                Try again
              </button>
              {/* A plain anchor, not next/link: the router may be what failed. */}
              {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
              <a href="/" className="btn btn-ghost">
                Go home
              </a>
            </div>
          </div>
        </main>
      </body>
    </html>
  );
}
