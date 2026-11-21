"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, Smartphone } from "lucide-react";
import { AuthForm, PortalLink } from "@/components/auth-form";
import { cx, Field, Spinner } from "@/components/ui";
import { ApiError, post } from "@/lib/api";

type Sent = { sent_to: string; resend_in: number; expires_in: number; dev_code?: string };

/** Doctor sign-in and sign-up with a mobile one-time code. One account per number. */
export function OtpLogin({ title, subtitle, footer, portal = "doctor", dark = true, next }: { title: React.ReactNode; subtitle: string; footer?: React.ReactNode; portal?: "doctor" | "patient"; dark?: boolean; next?: string }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [needsName, setNeedsName] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const [wait, setWait] = useState(0);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  async function request() {
    setErr("");
    setBusy(true);
    try {
      const r = await post<Sent>(`/api/auth/${portal}/otp/request`, { phone });
      setSent(r);
      setWait(r.resend_in);
      setCode("");
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't reach the server. Is the API running?");
    } finally {
      setBusy(false);
    }
  }

  async function verify() {
    setErr("");
    setBusy(true);
    try {
      const r = await post<{ next?: string; needs_name?: boolean }>(`/api/auth/${portal}/otp/verify`, { phone, code, full_name: name || null });
      if (r.needs_name) {
        setNeedsName(true);
        setBusy(false);
        return;
      }
      await qc.invalidateQueries({ queryKey: ["me", portal] });
      router.replace(r.next ?? (next && next.startsWith("/") ? next : "/appointments"));
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't reach the server. Is the API running?");
      setBusy(false);
    }
  }

  const inputCls = dark ? "field border-white/15 bg-white/[0.06] text-white placeholder:text-white/40 focus:border-lime focus:shadow-none" : "field";

  return (
    <div className={cx("w-full max-w-md", dark && "[&_.label]:text-white/70")}>
      <h1 className={cx("display text-5xl font-bold", dark ? "text-white" : "text-ink")}>{title}</h1>
      <p className={cx("mt-3", dark ? "text-white/60" : "text-ink-2")}>{subtitle}</p>
      <form
        onSubmit={(e) => { e.preventDefault(); if (sent) verify(); else request(); }}
        className="mt-8 space-y-4"
      >
        <Field label="Mobile number" hint={sent ? undefined : "Use your personal number. We'll send a 6-digit code."}>
          <div className="relative">
            <span className={cx("pointer-events-none absolute left-4 top-1/2 -translate-y-1/2", dark ? "text-white/50" : "text-ink-3")}>+91</span>
            <input
              value={phone}
              onChange={(e) => { setPhone(e.target.value); if (sent) { setSent(null); setNeedsName(false); } }}
              inputMode="numeric"
              autoComplete="tel-national"
              required
              placeholder="98xxxxxxxx"
              className={cx(inputCls, "pl-12")}
            />
          </div>
        </Field>

        {sent && (
          <Field label={`Code sent to ${sent.sent_to}`} hint="Valid for 5 minutes. 3 tries per code.">
            <input
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              required
              minLength={6}
              placeholder="6-digit code"
              className={cx(inputCls, "num", code && "tracking-[0.4em]")}
            />
          </Field>
        )}
        {needsName && (
          <Field label="Your name" hint="New here? We'll create your account with this name.">
            <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoFocus autoComplete="name" className={inputCls} />
          </Field>
        )}
        {sent?.dev_code && (
          <div className={cx("rounded-xl border border-dashed px-4 py-3 text-sm", dark ? "border-lime/40 text-white/70" : "border-brand/40 text-ink-2")}>
            Test mode, no SMS is sent. Your code is <b className={cx("num", dark ? "text-lime" : "text-brand")}>{sent.dev_code}</b>
          </div>
        )}

        {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
        <button disabled={busy || (!!sent && code.length !== 6) || (needsName && name.trim().length < 2)} className={cx("btn h-12 w-full text-base", dark ? "btn-lime" : "btn-primary")}>
          {busy ? <Spinner className={dark ? "text-brand-900" : "text-white"} /> : needsName ? <>Create account <ArrowRight className="size-4" /></> : sent ? <>Verify and continue <ArrowRight className="size-4" /></> : <><Smartphone className="size-4" /> Send code</>}
        </button>
        {sent && (
          <button type="button" disabled={wait > 0 || busy} onClick={request} className={cx("block w-full text-center text-sm font-semibold disabled:opacity-50", dark ? "text-white/60 hover:text-white" : "text-ink-3 hover:text-ink")}>
            {wait > 0 ? `Resend code in ${wait}s` : "Resend code"}
          </button>
        )}
      </form>
      {footer && <div className={cx("mt-6 text-sm", dark ? "text-white/60 [&_a]:text-lime" : "text-ink-3")}>{footer}</div>}
    </div>
  );
}

/** Doctor sign-in: mobile code by default, email and password for older accounts. */
export function DoctorLoginSwitch() {
  const [withEmail, setWithEmail] = useState(false);
  const footer = (
    <div className="space-y-2">
      <button type="button" onClick={() => setWithEmail((v) => !v)} className="font-semibold text-lime underline-offset-4 hover:underline">
        {withEmail ? "Sign in with a mobile code instead" : "Sign in with email and password instead"}
      </button>
      <div>New to NuvaLyf DocConnect? <PortalLink href="/doctor/join">Join as a doctor</PortalLink></div>
    </div>
  );
  return withEmail ? (
    <AuthForm dark portal="doctor" mode="login" title={<>Good to see you, doctor.</>} subtitle="Sign in to your queue, schedule and prescriptions." endpoint="/api/auth/doctor/login" footer={footer} />
  ) : (
    <OtpLogin title={<>Good to see you, doctor.</>} subtitle="Sign in with the mobile number you registered with." footer={footer} />
  );
}

/** Patient sign-in: mobile code by default (creates the account on first use), email and password as a fallback. */
export function PatientLoginSwitch({ next }: { next?: string }) {
  const [withEmail, setWithEmail] = useState(false);
  const footer = (
    <div className="space-y-2">
      <button type="button" onClick={() => setWithEmail((v) => !v)} className="font-semibold text-brand underline-offset-4 hover:underline">
        {withEmail ? "Sign in with a mobile code instead" : "Sign in with email and password instead"}
      </button>
      <div>Doctor? <PortalLink href="/doctor/login">Doctor sign in</PortalLink></div>
    </div>
  );
  return withEmail ? (
    <AuthForm portal="patient" mode="login" title={<>Welcome back.</>} subtitle="Sign in to book, track your queue and see your prescriptions." endpoint="/api/auth/patient/login" footer={footer} />
  ) : (
    <OtpLogin portal="patient" dark={false} next={next} title={<>Welcome.</>} subtitle="Sign in or create an account with your mobile number. No password needed." footer={footer} />
  );
}
