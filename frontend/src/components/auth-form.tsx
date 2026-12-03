"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ArrowRight, MailCheck } from "lucide-react";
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
type LoginResult = ({ mfa_required?: boolean; mfa_token?: string; mfa_enrolment_required?: boolean } & Partial<EmailStep>) | null;

/**
 * A sign-up, or a sign-in to an account whose email was never proved, answers with
 * this instead of a session: a code has gone to the address, and only entering it
 * (with the token, which ties the code to this one attempt) lets the person in.
 */
type EmailStep = {
  verification_required: true;
  verification_token: string;
  sent_to: string;
  resend_in: number;
  expires_in: number;
  dev_code?: string;
};

export function AuthForm({
  portal,
  mode,
  title,
  subtitle,
  endpoint,
  fields,
  footer,
  dark = false,
  passwordHint,
  passwordMinLength,
}: {
  portal: Portal;
  mode: "login" | "register";
  title: React.ReactNode;
  subtitle: string;
  endpoint: string;
  fields?: Extra[];
  footer?: React.ReactNode;
  dark?: boolean;
  /** Sign-up only: shown under the password field. Doctors get the staff rule (12+). */
  passwordHint?: string;
  passwordMinLength?: number;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // Set once the password is accepted and a second factor is still needed.
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  // Set once a code has been emailed; the form then asks for it.
  const [emailStep, setEmailStep] = useState<EmailStep | null>(null);
  const [emailCode, setEmailCode] = useState("");
  const [wait, setWait] = useState(0);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  async function signedIn(serverNext?: string) {
    await qc.invalidateQueries({ queryKey: ["me", portal] });
    const next = params.get("next");
    // The server knows where a doctor belongs (onboarding until verified); otherwise
    // back to the page that sent them here, or the portal's home.
    const target = serverNext?.startsWith("/") ? serverNext : next?.startsWith("/") ? next : HOME[portal];
    router.replace(target);
  }

  function showEmailStep(step: EmailStep) {
    setEmailStep(step);
    setEmailCode("");
    setWait(step.resend_in);
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string | number>;
    for (const f of fields ?? []) if (f.type === "number" && data[f.name] !== undefined) data[f.name] = Number(data[f.name]);
    try {
      const res = await post<LoginResult>(endpoint, data);
      if (res?.verification_required && res.verification_token) {
        showEmailStep(res as EmailStep);
        setBusy(false);
        return;
      }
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

  async function submitEmailCode(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!emailStep) return;
    setErr("");
    setNotice("");
    setBusy(true);
    try {
      const res = await post<{ next?: string }>(`/api/auth/${portal}/email-code/verify`, {
        verification_token: emailStep.verification_token,
        code: emailCode,
      });
      await signedIn(res?.next);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't reach the server. Is the API running?");
      setBusy(false);
    }
  }

  async function resendEmailCode() {
    if (!emailStep) return;
    setErr("");
    setNotice("");
    setBusy(true);
    try {
      const res = await post<EmailStep>(`/api/auth/${portal}/email-code/resend`, { verification_token: emailStep.verification_token });
      showEmailStep(res);
      setNotice(`We sent a new code to ${res.sent_to}. The earlier one no longer works.`);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't reach the server. Is the API running?");
    } finally {
      setBusy(false);
    }
  }

  function startAgain() {
    setMfaToken(null);
    setEmailStep(null);
    setEmailCode("");
    setNotice("");
    setErr("");
    setBusy(false);
  }

  const inputCls = cx("field", dark && "border-white/15 bg-white/[0.06] text-white placeholder:text-white/40 focus:border-lime focus:shadow-none");

  if (emailStep) {
    return (
      <div className={cx("w-full max-w-md", dark && "[&_.label]:text-white/70")}>
        <MailCheck className={cx("size-10", dark ? "text-lime" : "text-brand")} />
        <h1 className={cx("display mt-4 text-5xl font-bold", dark ? "text-white" : "text-ink")}>Check your email.</h1>
        <p className={cx("mt-3", dark ? "text-white/60" : "text-ink-2")}>
          We sent a 6-digit code to <b className={dark ? "text-white" : "text-ink"}>{emailStep.sent_to}</b>.{" "}
          {mode === "register" ? "Enter it to finish creating your account." : "Enter it to confirm your email address. You'll only need to do this once."}
        </p>
        <form onSubmit={submitEmailCode} className="mt-8 space-y-4">
          <Field label="Verification code" hint={`Valid for ${Math.round(emailStep.expires_in / 60)} minutes. Not there? Check your spam folder.`}>
            <input
              name="code"
              value={emailCode}
              onChange={(e) => setEmailCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              required
              autoFocus
              autoComplete="one-time-code"
              inputMode="numeric"
              minLength={6}
              maxLength={6}
              placeholder="6-digit code"
              className={cx(inputCls, "num", emailCode && "tracking-[0.4em]")}
            />
          </Field>
          {emailStep.dev_code && (
            <div className={cx("rounded-xl border border-dashed px-4 py-3 text-sm", dark ? "border-lime/40 text-white/70" : "border-brand/40 text-ink-2")}>
              Test mode, no email is sent. Your code is <b className={cx("num", dark ? "text-lime" : "text-brand")}>{emailStep.dev_code}</b>
            </div>
          )}
          {notice && <div className={cx("rounded-xl px-4 py-3 text-sm font-semibold", dark ? "bg-white/[0.06] text-white/80" : "bg-brand/5 text-brand")}>{notice}</div>}
          {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
          <button disabled={busy || emailCode.length !== 6} className={cx("btn h-12 w-full text-base", dark ? "btn-lime" : "btn-primary")}>
            {busy ? <Spinner className={dark ? "text-brand-900" : "text-white"} /> : <>Verify and continue <ArrowRight className="size-4" /></>}
          </button>
          <button type="button" disabled={wait > 0 || busy} onClick={resendEmailCode} className={cx("block w-full text-center text-sm font-semibold disabled:opacity-50", dark ? "text-white/60 hover:text-white" : "text-ink-3 hover:text-ink")}>
            {wait > 0 ? `Send a new code in ${wait}s` : "Send a new code"}
          </button>
        </form>
        <button type="button" onClick={startAgain} className={cx("mt-6 text-sm font-semibold underline-offset-4 hover:underline", dark ? "text-lime" : "text-brand")}>
          {mode === "register" ? "Use a different email" : "Start again"}
        </button>
      </div>
    );
  }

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
        <Field label="Email" hint={mode === "register" ? "We'll email you a code to confirm it's yours." : undefined}>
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
        <Field label="Password" hint={mode === "register" ? (passwordHint ?? "At least 8 characters. Mix three of: lowercase, uppercase, numbers, symbols, or use 16+.") : undefined}>
          <input name="password" type="password" required minLength={mode === "register" ? (passwordMinLength ?? 8) : 1} className={inputCls} autoComplete={mode === "register" ? "new-password" : "current-password"} />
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
