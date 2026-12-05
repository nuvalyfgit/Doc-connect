"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cx } from "@/components/ui";

/** Why a Google sign-in came back to the sign-in page (`?google=`), in words. */
export const GOOGLE_PROBLEM: Record<string, string> = {
  cancelled: "Google sign-in was cancelled.",
  expired: "That Google sign-in took too long or was already used. Please try again.",
  failed: "We couldn't confirm your Google account. Try again, or use your email and password.",
  disabled: "This account is disabled.",
  staff: "That email belongs to a doctor or admin account. Sign in on the doctor or admin page with your password.",
  mfa: "Your account uses an authenticator app. Sign in with your email and password, then the code.",
};

/**
 * "Continue with Google" for patients (product review 2.5). Shown only when the server
 * has a Google client configured; until then it renders nothing.
 */
export function GoogleSignIn({ next, dark }: { next: string; dark?: boolean }) {
  const { data } = useQuery({
    queryKey: ["google-signin"],
    queryFn: () => api<{ enabled: boolean }>("/api/auth/patient/google"),
    staleTime: 5 * 60_000,
  });
  if (data?.enabled !== true) return null;
  return (
    <div className="mt-8">
      {/* A full navigation, not fetch: the browser has to go to Google and back. */}
      <a
        href={`/api/auth/patient/google/start?next=${encodeURIComponent(next)}`}
        className={cx("btn h-12 w-full gap-3 text-base", dark ? "bg-white text-ink hover:bg-white/90" : "btn-ghost bg-white")}
      >
        <svg viewBox="0 0 48 48" className="size-5" aria-hidden>
          <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
          <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
          <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
          <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
        </svg>
        Continue with Google
      </a>
      <div className={cx("mt-6 flex items-center gap-3 text-xs font-semibold uppercase tracking-wide", dark ? "text-white/40" : "text-ink-3")}>
        <span className="h-px flex-1 bg-current opacity-30" /> or with email <span className="h-px flex-1 bg-current opacity-30" />
      </div>
    </div>
  );
}
