"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Check, Circle } from "lucide-react";
import { cx, Empty, Logo, PageLoader, Spinner } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";
import { passwordChecks, type PasswordPolicy } from "@/lib/password-policy";

type Invite = { email: string; doctor_name: string; has_account: boolean };

/** Accept a front-desk invitation (product review 4.1). The emailed link proves the address. */
function Join() {
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const token = params.get("token") ?? "";
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const invite = useQuery({
    queryKey: ["desk-invite", token],
    queryFn: () => post<Invite>("/api/auth/desk/invite/check", { token }),
    enabled: !!token,
    retry: false,
  });
  const policy = useQuery({
    queryKey: ["password-policy", "desk"],
    queryFn: () => api<PasswordPolicy>("/api/auth/desk/password-policy"),
  });
  const accept = useMutation({
    mutationFn: () => post("/api/auth/desk/invite/accept", { token, password, full_name: invite.data?.has_account ? null : name }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["me", "desk"] });
      router.replace("/desk");
    },
    onError: (e) => setErr(e instanceof ApiError ? e.message : "Couldn't join. Please try again."),
  });

  if (!token) return <Empty title="This link is incomplete" body="Open the link from the invitation email again." />;
  if (invite.isLoading) return <PageLoader />;
  if (invite.error || !invite.data)
    return <Empty title="Invitation not valid" body={invite.error instanceof ApiError ? invite.error.message : "Please try again."} />;
  const inv = invite.data;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setErr("");
        accept.mutate();
      }}
      className="w-full max-w-md space-y-4"
    >
      <div>
        <div className="eyebrow text-brand">Front desk invitation</div>
        <h1 className="display mt-2 text-4xl font-extrabold">Join {inv.doctor_name}&apos;s desk</h1>
        <p className="mt-2 text-sm text-ink-3">
          You&apos;ll see today&apos;s patient line, add walk-ins and mark arrivals. Prescriptions and medical records stay with the doctor.
        </p>
      </div>
      <label className="block">
        <span className="label">Email</span>
        <input value={inv.email} readOnly className="field h-11 bg-mint-50" />
      </label>
      {!inv.has_account && (
        <label className="block">
          <span className="label">Your full name</span>
          <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={120} autoFocus className="field h-11" />
        </label>
      )}
      <label className="block">
        <span className="label">{inv.has_account ? "Your desk password" : "Choose a password"}</span>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete={inv.has_account ? "current-password" : "new-password"} className="field h-11" />
        {!inv.has_account && policy.data && (
          <ul className="mt-2 space-y-1 text-xs">
            {passwordChecks(password, policy.data).map((c) => (
              <li key={c.label} className={cx("flex items-center gap-1.5", c.ok ? "text-brand" : "text-ink-3")}>
                {c.ok ? <Check className="size-3.5" /> : <Circle className="size-3.5" />} {c.label}
              </li>
            ))}
          </ul>
        )}
      </label>
      {err && <div className="rounded-xl bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-danger">{err}</div>}
      <button disabled={accept.isPending} className="btn btn-primary h-12 w-full">
        {accept.isPending ? <Spinner className="text-white" /> : "Join the desk"}
      </button>
    </form>
  );
}

export default function DeskJoin() {
  return (
    <div className="flex min-h-dvh flex-col px-6 py-6 sm:px-12">
      <Logo />
      <div className="flex flex-1 items-center justify-center py-16">
        <Suspense fallback={<PageLoader />}>
          <Join />
        </Suspense>
      </div>
    </div>
  );
}
