"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { PhoneOff, Video } from "lucide-react";
import { useToast } from "@/components/providers";
import { Spinner } from "@/components/ui";
import { ApiError, post } from "@/lib/api";

export type JoinInfo = { provider: "100ms" | "test"; url: string | null; room_id: string; role: "doctor" | "patient" };

/** Full-screen call. 100ms's ready-made call page in a frame; a placeholder in test mode. */
export function VideoCall({ info, title, onLeave }: { info: JoinInfo; title: string; onLeave: () => void }) {
  return (
    <div className="fixed inset-0 z-[60] flex flex-col bg-brand-900 text-white">
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <div className="flex items-center gap-2 font-bold"><Video className="size-5 text-lime" /> {title}</div>
        <button onClick={onLeave} className="btn h-10 bg-danger px-4 text-white"><PhoneOff className="size-4" /> Leave</button>
      </div>
      {info.url ? (
        <iframe src={info.url} title={title} allow="camera; microphone; display-capture; autoplay; fullscreen" className="min-h-0 flex-1 border-0 bg-black" />
      ) : (
        <div className="grid flex-1 place-items-center p-6 text-center">
          <div className="max-w-md">
            <Video className="mx-auto size-12 text-lime" />
            <div className="display mt-4 text-3xl font-bold">Test video room</div>
            <p className="mt-2 text-white/70">
              The video service isn&apos;t connected yet, so this stands in for the call. Once the 100ms keys are added, the real call
              opens here with camera and microphone.
            </p>
            <p className="num mt-4 text-xs text-white/40">Room {info.room_id} · joined as {info.role}</p>
          </div>
        </div>
      )}
      <p className="px-4 py-2 text-center text-[11px] text-white/40">Consult under the Telemedicine Practice Guidelines 2020. Calls are not recorded.</p>
    </div>
  );
}

/** Button that joins (or rejoins) a video consult and opens the call screen. */
export function JoinVideoButton({ path, label, title, className, onJoined }: { path: string; label: string; title: string; className?: string; onJoined?: () => void }) {
  const toast = useToast();
  const [info, setInfo] = useState<JoinInfo | null>(null);
  const join = useMutation({
    mutationFn: () => post<JoinInfo>(path),
    onSuccess: (r) => { setInfo(r); onJoined?.(); },
    onError: (e) => toast(e instanceof ApiError ? e.message : "Couldn't join the call", "err"),
  });
  return (
    <>
      <button onClick={() => join.mutate()} disabled={join.isPending} className={className ?? "btn btn-primary"}>
        {join.isPending ? <Spinner className="text-current" /> : <><Video className="size-4" /> {label}</>}
      </button>
      {info && <VideoCall info={info} title={title} onLeave={() => setInfo(null)} />}
    </>
  );
}
