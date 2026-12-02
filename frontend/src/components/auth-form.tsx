"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { ApiError, post } from "@/lib/api";
import type { Portal } from "@/lib/types";
import { cx, Field, Logo, Spinner } from "@/components/ui";

type Extra = { name: string; label: string; type?: string; options?: { value: string; label: string }[]; required?: boolean; hint?: string };

const HOME: Record<Portal, string> = { patient: "/appointments", doctor: "/doctor", admin: "/admin" };

/**
 * What a sign-in can answer. Administrators with a second factor get `mfa_required`
 * and a short-lived `mfa_token` instead of a session; one who must set a second factor
 * up gets a session confined to that (`mfa_enrolment_required`).
 */
type LoginResult = { mfa_required?: boolean; mfa_token?: string; mfa_enrolment_required?: boolean } | null;

export function AuthForm({
  portal,
  mode,
  title,
  subtitle,
  endpoint,
  fields,
  footer,
  dark = false,
}: {
  portal: Portal;
  mode: "login" | "register";
  title: React.ReactNode;
  subtitle: string;
  endpoint: string;
  fields?: Extra[];
  footer?: React.ReactNode;
  dark?: boolean;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // Set once the password is accepted and a second factor is still needed.
  const [mfaToken, setMfaToken] = useState<string | null>(null);

  async function signedIn() {
    await qc.invalidateQueries({ queryKey: ["me", portal] });
    const next = params.get("next");
    router.replace(next && next.startsWith("/") ? next : HOME[portal]);
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string | number>;
    for (const f of fields ?? []) if (f.type === "number" && data[f.name] !== undefined) data[f.name] = Number(data[f.name]);
    try {
      const res = await post<LoginResult>(endpoint, data);
      if (res?.mfa_required && res.mfa_token) {
        // No session yet: this used to be ignored and the redirect bounced straight back
        // here, so an administrator who had set up MFA could not sign in at all.
        setMfaToken(res.mfa_token);
        setBusy(false);
        return;
      }
      if (res?.mfa_enrolment_required && portal === "admin") {
        await qc.invalidateQueries({ queryKey: ["me", portal] });
        router.replace("/admin/security");
        return;
      }
      await signedIn();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't reach the server. Is the API running?");
      setBusy(false);
    }
  }

  async function submitCode(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!mfaToken) return;
    setErr("");
    setBusy(true);
    const code = String(new FormData(e.currentTarget).get("code") ?? "").trim();
    try {
      await post(`/api/auth/${portal}/login/mfa`, { mfa_token: mfaToken, code });
      await signedIn();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't reach the server. Is the API running?");
      setBusy(false);
    }
  }

  function startAgain() {
    setMfaToken(null);
    setErr("");
    setBusy(false);
  }

  const inputCls = cx("field", dark && "border-white/15 bg-white/[0.06] text-white placeholder:text-white/40 focus:border-lime focus:shadow-none");

  if (mfaToken) {
    return (
      <div className={cx("w-full max-w-md", dark && "[&_.label]:text-white/70")}>
        <h1 className={cx("display text-5xl font-bold", dark ? "text-white" : "text-ink")}>One more step.</h1>
        <p className={cx("mt-3", dark ? "text-white/60" : "text-ink-2")}>Enter the 6-digit code from your authenticator app.</p>
        <form onSubmit={submitCode} className="mt-8 space-y-4">
          <Field label="Code" hint="Lost your phone? Enter one of your recovery codes instead.">
            <input
              name="code"
              required
              autoFocus
              autoComplete="one-time-code"
              inputMode="text"
              spellCheck={false}
              maxLength={11}
              placeholder="123456"
              className={cx(inputCls, "num tracking-[0.2em]")}
            />
          </Field>
          {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
          <button disabled={busy} className={cx("btn h-12 w-full text-base", dark ? "btn-lime" : "btn-primary")}>
            {busy ? <Spinner className={dark ? "text-brand-900" : "text-white"} /> : <>Verify <ArrowRight className="size-4" /></>}
          </button>
        </form>
        <button type="button" onClick={startAgain} className={cx("mt-6 text-sm font-semibold underline-offset-4 hover:underline", dark ? "text-lime" : "text-brand")}>
          Start again
        </button>
      </div>
    );
  }

  return (
    <div className={cx("w-full max-w-md", dark && "[&_.label]:text-white/70")}>
      <h1 className={cx("display text-5xl font-bold", dark ? "text-white" : "text-ink")}>{title}</h1>
      <p className={cx("mt-3", dark ? "text-white/60" : "text-ink-2")}>{subtitle}</p>
      <form onSubmit={submit} className="mt-8 space-y-4">
        {mode === "register" && (
          <Field label="Full name">
            <input name="full_name" required minLength={2} className={inputCls} autoComplete="name" />
          </Field>
        )}
        <Field label="Email">
          <input name="email" type="email" required className={inputCls} autoComplete="email" />
        </Field>
        {mode === "register" && (
          <Field label="Mobile number">
            <input name="phone" type="tel" className={inputCls} autoComplete="tel" placeholder="98xxxxxxxx" />
          </Field>
        )}
        {fields?.map((f) => (
          <Field key={f.name} label={f.label} hint={f.hint}>
            {f.options ? (
              <select name={f.name} required={f.required} className={inputCls}>
                {f.options.map((o) => (
                  <option key={o.value} value={o.value} className="text-ink">{o.label}</option>
                ))}
              </select>
            ) : (
              <input name={f.name} type={f.type ?? "text"} required={f.required} className={inputCls} min={f.type === "number" ? 0 : undefined} />
            )}
          </Field>
        ))}
        <Field label="Password" hint={mode === "register" ? "At least 8 characters" : undefined}>
          <input name="password" type="password" required minLength={mode === "register" ? 8 : 1} className={inputCls} autoComplete={mode === "register" ? "new-password" : "current-password"} />
        </Field>
        {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
        <button disabled={busy} className={cx("btn h-12 w-full text-base", dark ? "btn-lime" : "btn-primary")}>
          {busy ? <Spinner className={dark ? "text-brand-900" : "text-white"} /> : <>{mode === "login" ? "Sign in" : "Create account"} <ArrowRight className="size-4" /></>}
        </button>
      </form>
      {footer && <div className={cx("mt-6 text-sm", dark ? "text-white/60 [&_a]:text-lime" : "text-ink-3")}>{footer}</div>}
    </div>
  );
}

/** Split-screen frame for patient auth pages. */
export function AuthFrame({ children, aside }: { children: React.ReactNode; aside: React.ReactNode }) {
  return (
    <div className="grid min-h-[calc(100dvh-4rem)] lg:grid-cols-2">
      <div className="flex items-center justify-center px-4 py-16 sm:px-10">{children}</div>
      <div className="relative hidden overflow-hidden bg-brand lg:block">
        <div className="dot-grid-dark absolute inset-0" />
        <div className="relative flex h-full flex-col justify-end p-14 text-white">{aside}</div>
      </div>
    </div>
  );
}

export function PortalLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="font-semibold text-brand underline-offset-4 hover:underline">
      {children}
    </Link>
  );
}

export { Logo };
