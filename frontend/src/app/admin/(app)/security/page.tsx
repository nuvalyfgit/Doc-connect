"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Copy, Download, KeyRound, ShieldAlert, ShieldCheck } from "lucide-react";
import { AdminTitle, useAdmin } from "@/components/admin/shell";
import { useToast } from "@/components/providers";
import { QR } from "@/components/qr";
import { Field, PageLoader } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";

type MfaStatus = { required: boolean; enrolled: boolean; recovery_codes_remaining: number };
type Started = { secret: string; otpauth_uri: string };
type Codes = { recovery_codes: string[] };

const errorText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

export default function Security() {
  const qc = useQueryClient();
  const router = useRouter();
  const { data: admin } = useAdmin();
  const { data: status, isLoading } = useQuery({
    queryKey: ["admin-mfa"],
    queryFn: () => api<MfaStatus>("/api/admin/mfa"),
  });
  // Shown exactly once, straight after they are issued: only hashes are stored.
  const [codes, setCodes] = useState<string[] | null>(null);
  const [justEnrolled, setJustEnrolled] = useState(false);

  async function refresh() {
    // admin-me carries the MFA state the dashboard routes on; it must not go stale.
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["admin-mfa"] }),
      qc.invalidateQueries({ queryKey: ["admin-me"] }),
    ]);
  }

  if (isLoading || !status || !admin) return <PageLoader />;

  if (codes) {
    return (
      <>
        <AdminTitle title="Save your recovery codes" sub="Each one signs you in once if you lose your phone. They will not be shown again." />
        <RecoveryCodes
          codes={codes}
          doneLabel={justEnrolled ? "Continue to the dashboard" : "Done"}
          onDone={() => {
            if (justEnrolled) router.replace("/admin");
            else setCodes(null);
          }}
        />
      </>
    );
  }

  return (
    <>
      <AdminTitle title="Security" sub="Your authenticator app and recovery codes." />
      {status.enrolled ? (
        <Enrolled
          remaining={status.recovery_codes_remaining}
          onNewCodes={async (fresh) => {
            setJustEnrolled(false);
            setCodes(fresh);
            await refresh();
          }}
        />
      ) : (
        <Enrol
          required={status.required}
          onEnrolled={async (fresh) => {
            setJustEnrolled(true);
            setCodes(fresh);
            await refresh();
          }}
        />
      )}
    </>
  );
}

function Enrol({ required, onEnrolled }: { required: boolean; onEnrolled: (codes: string[]) => void }) {
  const [started, setStarted] = useState<Started | null>(null);
  const [code, setCode] = useState("");
  const start = useMutation({
    mutationFn: () => post<Started>("/api/admin/mfa/start"),
    onSuccess: (s) => {
      setStarted(s);
      setCode("");
    },
  });
  const confirm = useMutation({
    mutationFn: () => post<Codes>("/api/admin/mfa/confirm", { code: code.replace(/\s/g, "") }),
    onSuccess: (r) => onEnrolled(r.recovery_codes),
  });

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr]">
      <section className="rounded-xl border border-line bg-white p-6">
        {required ? (
          <p className="flex items-start gap-3 rounded-lg bg-[#fff7ed] p-4 text-sm font-semibold text-ink">
            <ShieldAlert className="mt-0.5 size-5 shrink-0 text-[#c2410c]" />
            Your account needs an authenticator app before you can use the dashboard. It takes about a minute.
          </p>
        ) : (
          <p className="flex items-start gap-3 rounded-lg bg-mint-50 p-4 text-sm text-ink-2">
            <KeyRound className="mt-0.5 size-5 shrink-0 text-brand" />
            Add a second step to your sign-in, so a stolen password alone cannot open the dashboard.
          </p>
        )}
        <ol className="mt-6 space-y-3 text-sm text-ink-2">
          <li><span className="font-bold text-ink">1.</span> Install an authenticator app: Google Authenticator, Microsoft Authenticator, 1Password or Authy.</li>
          <li><span className="font-bold text-ink">2.</span> Scan the code with it, or type the setup key.</li>
          <li><span className="font-bold text-ink">3.</span> Enter the 6-digit code it shows.</li>
        </ol>
        {!started && (
          <button onClick={() => start.mutate()} disabled={start.isPending} className="btn btn-primary mt-6">
            {start.isPending ? "Starting…" : "Set up authenticator app"}
          </button>
        )}
        {start.error && <p className="mt-3 text-sm font-semibold text-danger">{errorText(start.error, "Could not start setup")}</p>}
      </section>

      {started && (
        <section className="rounded-xl border border-line bg-white p-6">
          <div className="flex flex-wrap items-start gap-6">
            <QR value={started.otpauth_uri} size={184} className="shrink-0 rounded-lg border border-line p-2" />
            <div className="min-w-0 flex-1">
              <div className="eyebrow text-ink-3">Setup key</div>
              {/* Grouped in fours so it can be typed without losing your place. */}
              <code className="num mt-1 block break-all rounded-lg bg-mint-50 px-3 py-2 text-sm font-bold tracking-wider">
                {started.secret.match(/.{1,4}/g)?.join(" ")}
              </code>
              <p className="mt-2 text-xs text-ink-3">Time-based, 6 digits. Starting again makes a new key and this one stops working.</p>
            </div>
          </div>
          <form
            className="mt-6"
            onSubmit={(e) => {
              e.preventDefault();
              confirm.mutate();
            }}
          >
            <Field label="Code from the app">
              <div className="flex items-end gap-3">
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  required
                  autoFocus
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  pattern="[0-9 ]{6,7}"
                  maxLength={7}
                  placeholder="123456"
                  aria-label="Code from the app"
                  className="field num w-40 tracking-[0.2em]"
                />
                <button type="submit" disabled={confirm.isPending} className="btn btn-primary">
                  {confirm.isPending ? "Checking…" : "Turn on"}
                </button>
              </div>
            </Field>
            {confirm.error && <p className="mt-3 text-sm font-semibold text-danger">{errorText(confirm.error, "Could not confirm the code")}</p>}
          </form>
          <button type="button" onClick={() => start.mutate()} disabled={start.isPending} className="mt-4 text-sm font-semibold text-brand underline-offset-4 hover:underline">
            Start again with a new key
          </button>
        </section>
      )}
    </div>
  );
}

function Enrolled({ remaining, onNewCodes }: { remaining: number; onNewCodes: (codes: string[]) => void }) {
  const [code, setCode] = useState("");
  const reissue = useMutation({
    mutationFn: () => post<Codes>("/api/admin/mfa/recovery-codes", { code: code.replace(/\s/g, "") }),
    onSuccess: (r) => {
      setCode("");
      onNewCodes(r.recovery_codes);
    },
  });
  const low = remaining <= 2;

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="rounded-xl border border-line bg-white p-6">
        <p className="flex items-center gap-3 font-bold text-ink">
          <ShieldCheck className="size-5 text-brand" /> Authenticator app is on.
        </p>
        <p className="mt-2 text-sm text-ink-2">Every sign-in asks for a code from it.</p>
        <p className={`mt-4 rounded-lg px-4 py-3 text-sm ${low ? "bg-[#fff7ed] font-semibold text-ink" : "bg-mint-50 text-ink-2"}`}>
          <span className="num font-bold">{remaining}</span> recovery {remaining === 1 ? "code" : "codes"} left.
          {low && " Get a new set before you run out."}
        </p>
      </section>

      <section className="rounded-xl border border-line bg-white p-6">
        <h2 className="display text-2xl font-bold">New recovery codes</h2>
        <p className="mt-2 text-sm text-ink-2">Replaces every code you have now. A current code from your app proves it is you.</p>
        <form
          className="mt-4 flex items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            reissue.mutate();
          }}
        >
          <label className="block">
            <span className="label">Code from the app</span>
            <input
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
              autoComplete="one-time-code"
              inputMode="numeric"
              pattern="[0-9 ]{6,7}"
              maxLength={7}
              placeholder="123456"
              className="field num w-40 tracking-[0.2em]"
            />
          </label>
          <button type="submit" disabled={reissue.isPending} className="btn btn-primary">
            {reissue.isPending ? "Checking…" : "Get new codes"}
          </button>
        </form>
        {reissue.error && <p className="mt-3 text-sm font-semibold text-danger">{errorText(reissue.error, "Could not issue new codes")}</p>}
      </section>
    </div>
  );
}

function RecoveryCodes({ codes, doneLabel, onDone }: { codes: string[]; doneLabel: string; onDone: () => void }) {
  const toast = useToast();
  const [saved, setSaved] = useState(false);

  function copy() {
    navigator.clipboard.writeText(codes.join("\n")).then(
      () => toast("Recovery codes copied"),
      () => toast("Could not copy. Download them instead.", "err"),
    );
  }

  function download() {
    const text = ["DocConnect recovery codes", "Each code signs you in once.", "", ...codes, ""].join("\n");
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "docconnect-recovery-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="max-w-xl rounded-xl border border-line bg-white p-6">
      <ul className="grid grid-cols-2 gap-2">
        {codes.map((c) => (
          <li key={c} className="num rounded-lg bg-mint-50 px-3 py-2 text-center font-bold tracking-wider">{c}</li>
        ))}
      </ul>
      <div className="mt-4 flex flex-wrap gap-3">
        <button type="button" onClick={copy} className="btn btn-ghost btn-sm"><Copy className="size-4" /> Copy</button>
        <button type="button" onClick={download} className="btn btn-ghost btn-sm"><Download className="size-4" /> Download</button>
      </div>
      <label className="mt-6 flex items-center gap-3 text-sm font-semibold">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} className="size-4" />
        I have saved these somewhere safe.
      </label>
      <button type="button" onClick={onDone} disabled={!saved} className="btn btn-primary mt-4">{doneLabel}</button>
    </section>
  );
}
