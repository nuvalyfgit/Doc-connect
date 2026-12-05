"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ArrowRight, Check, Circle, Eye, EyeOff, MailCheck } from "lucide-react";
import { GOOGLE_PROBLEM, GoogleSignIn } from "@/components/google-sign-in";
import { useToast } from "@/components/providers";
import { api, ApiError, post } from "@/lib/api";
import { safeNext, withNext } from "@/lib/nav";
import { passwordChecks, type PasswordPolicy } from "@/lib/password-policy";
import type { Portal } from "@/lib/types";
import { cx, Field, Logo, Spinner } from "@/components/ui";

type Extra = { name: string; label: string; type?: string; options?: { value: string; label: string }[]; required?: boolean; hint?: string };

const HOME: Record<Portal, string> = { patient: "/appointments", doctor: "/doctor", admin: "/admin", desk: "/desk" };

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
  const toast = useToast();
  const [err, setErr] = useState("");
  const [password, setPassword] = useState("");
  // The rule the server will apply (10 for patients, 12 for doctors and admins), read
  // from the server so the hint cannot drift from it (product review 2.3).
  const { data: policy } = useQuery({
    queryKey: ["password-policy", portal],
    queryFn: () => api<PasswordPolicy>(`/api/auth/${portal}/password-policy`),
    enabled: mode === "register",
    staleTime: Infinity,
  });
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
    // The server knows where a doctor belongs (onboarding until verified); otherwise
    // back to the page that sent them here (the doctor and slot they were booking,
    // review 2.8), or the portal's home. Only paths on this site: see safeNext.
    router.replace(safeNext(serverNext) ?? safeNext(params.get("next")) ?? HOME[portal]);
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
      const res = await post<{ next?: string; user?: { full_name?: string } }>(`/api/auth/${portal}/email-code/verify`, {
        verification_token: emailStep.verification_token,
        code: emailCode,
      });
      if (mode === "register") {
        // Review 2.6: say so. The redirect alone left people unsure it had worked.
        const first = res?.user?.full_name?.replace(/^Dr\.?\s+/i, "").split(" ")[0];
        toast(first ? `Account created. Welcome, ${first}!` : "Account created. Welcome!");
      }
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
      {portal === "patient" && <GoogleSignIn dark={dark} next={safeNext(params.get("next")) ?? HOME.patient} />}
      {GOOGLE_PROBLEM[params.get("google") ?? ""] && (
        <div className="mt-6 rounded-xl bg-[#fffbeb] px-4 py-3 text-sm font-semibold text-warn">{GOOGLE_PROBLEM[params.get("google")!]}</div>
      )}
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
        <Field label="Password">
          <PasswordInput
            value={password}
            onChange={setPassword}
            className={inputCls}
            dark={dark}
            minLength={mode === "register" ? policy?.min_length : undefined}
            autoComplete={mode === "register" ? "new-password" : "current-password"}
          />
          {mode === "register" && policy && (
            <ul className="mt-2 space-y-1 text-xs" aria-live="polite">
              {passwordChecks(password, policy).map((c) => (
                <li key={c.label} className={cx("flex items-start gap-1.5", c.ok ? (dark ? "text-lime" : "text-brand") : dark ? "text-white/50" : "text-ink-3")}>
                  {c.ok ? <Check className="mt-px size-3.5 shrink-0" /> : <Circle className="mt-px size-3.5 shrink-0" />}
                  <span>{c.label}</span>
                </li>
              ))}
            </ul>
          )}
        </Field>
        {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
        <button disabled={busy} className={cx("btn h-12 w-full text-base", dark ? "btn-lime" : "btn-primary")}>
          {busy ? (
            // Sending the code waits for the mail server, a few seconds (review 2.4): say so.
            <>
              <Spinner className={dark ? "text-brand-900" : "text-white"} />
              {mode === "register" && <span className="ml-2">Sending your code…</span>}
            </>
          ) : (
            <>{mode === "login" ? "Sign in" : "Create account"} <ArrowRight className="size-4" /></>
          )}
        </button>
      </form>
      {footer && <div className={cx("mt-6 text-sm", dark ? "text-white/60 [&_a]:text-lime" : "text-ink-3")}>{footer}</div>}
    </div>
  );
}

/** A password field with a Show/Hide button (product review 2.3). */
export function PasswordInput({
  value,
  onChange,
  className,
  dark = false,
  minLength,
  autoComplete,
  name = "password",
}: {
  value: string;
  onChange: (v: string) => void;
  className: string;
  dark?: boolean;
  minLength?: number;
  autoComplete: string;
  name?: string;
}) {
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      <input
        name={name}
        type={shown ? "text" : "password"}
        required
        minLength={minLength}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        autoCapitalize="none"
        spellCheck={false}
        className={cx(className, "pr-12")}
      />
      <button
        type="button"
        onClick={() => setShown((v) => !v)}
        aria-label={shown ? "Hide password" : "Show password"}
        aria-pressed={shown}
        className={cx("absolute inset-y-0 right-0 grid w-12 place-items-center rounded-r-xl", dark ? "text-white/50 hover:text-white" : "text-ink-3 hover:text-ink")}
      >
        {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </div>
  );
}

/**
 * A link to the other auth page (sign-in <-> sign-up) that keeps `?next=`, so a patient
 * who was booking a doctor and switches to "Create an account" still comes back to that
 * doctor and slot afterwards (product review 2.8).
 */
export function CarryNextLink({ href, children }: { href: string; children: React.ReactNode }) {
  const params = useSearchParams();
  return <PortalLink href={withNext(href, params.get("next"))}>{children}</PortalLink>;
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
