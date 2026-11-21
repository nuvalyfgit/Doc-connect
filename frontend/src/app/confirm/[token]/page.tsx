"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { Check, X } from "lucide-react";
import { Avatar, Logo, PageLoader, Spinner } from "@/components/ui";
import { api, ApiError, post } from "@/lib/api";

type Info = { doctor: string; registration_no: string; council: string; photo: string | null; facility: string; status: string };

/** Gate III: the facility's reception confirms the doctor consults there. No login needed; the link is single-use. */
export default function ConfirmWorkplace() {
  const { token } = useParams<{ token: string }>();
  const { data, error, isLoading, refetch } = useQuery({ queryKey: ["confirm", token], queryFn: () => api<Info>(`/api/workplace-confirm/${token}`), retry: false });
  const decide = useMutation({ mutationFn: (decision: string) => post(`/api/workplace-confirm/${token}`, { decision }), onSettled: () => refetch() });
  const done = decide.data as { status: string } | undefined;

  return (
    <div className="grid min-h-dvh place-items-center bg-mint-50 px-4">
      <div className="w-full max-w-md rounded-2xl border border-line bg-white p-7">
        <Logo />
        {isLoading ? <PageLoader /> : error || !data ? (
          <p className="mt-6 text-ink-2">{error instanceof ApiError ? error.message : "This link isn't valid."}</p>
        ) : done || data.status !== "sent" ? (
          <p className="mt-6 text-lg font-semibold">
            {(done?.status ?? data.status) === "approved" ? "Thank you. You've confirmed the doctor works at your facility."
              : (done?.status ?? data.status) === "declined" ? "Thank you. We've noted that the doctor doesn't work at your facility."
              : data.status === "expired" ? "This link has expired. The doctor can send a new one." : "This link has already been used."}
          </p>
        ) : (
          <>
            <div className="mt-6 flex items-center gap-4">
              {data.photo ? <img src={data.photo} alt="" className="size-16 rounded-full object-cover" /> : <Avatar name={data.doctor} size={64} />}
              <div><div className="display text-2xl font-bold">{data.doctor}</div><div className="num text-sm text-ink-3">Reg. No. {data.registration_no} · {data.council}</div></div>
            </div>
            <p className="mt-5 text-ink-2">has listed <b>{data.facility}</b> as their workplace on NuvaLyf DocConnect. Do they consult at your facility?</p>
            {decide.error && <p className="mt-3 text-sm text-danger">{decide.error instanceof ApiError ? decide.error.message : "Something went wrong"}</p>}
            <div className="mt-6 grid grid-cols-2 gap-3">
              <button onClick={() => decide.mutate("decline")} disabled={decide.isPending} className="btn btn-ghost h-12 text-danger"><X className="size-4" /> Decline</button>
              <button onClick={() => decide.mutate("approve")} disabled={decide.isPending} className="btn btn-primary h-12">{decide.isPending ? <Spinner className="text-white" /> : <><Check className="size-4" /> Approve</>}</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
