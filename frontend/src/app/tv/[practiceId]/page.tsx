"use client";

import { useQuery } from "@tanstack/react-query";
import Image from "next/image";
import { useParams } from "next/navigation";
import { AlertTriangle, Maximize2 } from "lucide-react";
import { QR, useOrigin } from "@/components/qr";
import { cx, FlapNumber, useNow } from "@/components/ui";
import { api } from "@/lib/api";
import { time12 } from "@/lib/format";
import type { ClinicQueue } from "@/lib/types";

/** Waiting-room TV. Open it full screen on the clinic's TV or a spare laptop.
 *  Shows token numbers only, never names. */
export default function ClinicTV() {
  const { practiceId } = useParams<{ practiceId: string }>();
  const origin = useOrigin();
  const now = useNow(1000);
  const { data: q, error } = useQuery({
    queryKey: ["tv", practiceId],
    queryFn: () => api<ClinicQueue>(`/api/clinic-queue/${practiceId}`),
    refetchInterval: 5000,
    retry: true,
  });

  if (error && !q) return <div className="grid min-h-dvh place-items-center bg-brand-900 text-2xl font-bold text-white">This screen link isn&apos;t valid.</div>;

  const serving = q?.now_serving ?? null;
  const flapValue = serving === null ? null : serving >= 100 ? serving - 100 : serving;
  const checkinUrl = `${origin}/checkin/${practiceId}`;

  return (
    <div className="dot-grid-dark relative flex h-dvh flex-col overflow-hidden bg-brand-900 text-white">
      {/* top bar */}
      <header className="flex items-center justify-between gap-6 px-[3vw] py-[2.5vh]">
        <div className="flex items-center gap-5">
          <Image src="/brand/nuvalyf-on-dark.png" alt="NuvaLyf" width={319} height={93} className="h-[5vh] w-auto" priority />
          <span className="h-[4vh] w-px bg-white/20" />
          <div>
            <div className="display text-[2.6vh] font-bold">{q?.practice.clinic?.name ?? ""}</div>
            <div className="text-[1.8vh] text-white/60">{q ? `${q.doctor.name} · ${q.doctor.specialty}` : ""}</div>
          </div>
        </div>
        <div className="flex items-center gap-6">
          <div className="num text-[4.2vh] font-bold tabular-nums">
            {now.getHours() % 12 || 12}
            <span className="animate-blink text-lime">:</span>
            {String(now.getMinutes()).padStart(2, "0")}
            <span className="ml-2 text-[2.2vh] text-white/50">{now.getHours() < 12 ? "AM" : "PM"}</span>
          </div>
          <button
            onClick={() => document.documentElement.requestFullscreen?.()}
            className="grid size-10 place-items-center rounded-full bg-white/10 text-white/70 hover:bg-white/20"
            aria-label="Full screen"
          >
            <Maximize2 className="size-4" />
          </button>
        </div>
      </header>

      {q?.notice && (
        <div className="mx-[3vw] flex items-center gap-4 rounded-[2vh] bg-lime px-[2vw] py-[1.6vh] text-brand-900">
          <AlertTriangle className="size-[3.4vh] shrink-0" />
          <span className="display text-[3.2vh] font-bold">{q.notice}</span>
        </div>
      )}

      <main className="grid min-h-0 flex-1 grid-cols-[1.25fr_1fr] gap-[3vw] px-[3vw] py-[2.5vh]">
        {/* now serving */}
        <section className="flex flex-col justify-center">
          <div className="eyebrow flex items-center gap-3 !text-[2vh] text-lime">
            <span className={cx("size-[1.2vh] rounded-full bg-lime", serving !== null && "animate-pulse")} /> Now serving
          </div>
          <FlapNumber value={flapValue} className="mt-[3vh] text-[24vh]" />
          <div className="mt-[3vh] text-[2.6vh] text-white/70">
            {q?.closed
              ? "The clinic is closed today."
              : !q?.started
                ? "The doctor hasn't started yet."
                : serving !== null && serving >= 100
                  ? "Walk-in patient"
                  : q && q.delay_minutes >= 5
                    ? `Running about ${q.delay_minutes} min behind`
                    : "Please keep your token ready"}
          </div>
        </section>

        {/* up next */}
        <section className="flex min-h-0 flex-col overflow-hidden rounded-[3vh] bg-black/25 p-[3vh]">
          <div className="flex items-baseline justify-between">
            <span className="eyebrow !text-[1.8vh] text-white/60">Up next</span>
            <span className="num text-[1.8vh] text-white/40">{q?.waiting ?? 0} waiting</span>
          </div>
          <ol className="mt-[2vh] flex-1 space-y-[1.2vh] overflow-hidden">
            {q?.next.slice(0, 5).map((n, i) => (
              <li
                key={n.token}
                className={cx(
                  "flex items-center justify-between rounded-[1.8vh] px-[2vw] py-[1.5vh]",
                  i === 0 ? "bg-lime text-brand-900" : "bg-white/[0.06]",
                )}
              >
                <span className="num text-[5.2vh] font-bold leading-none">{n.token >= 100 ? `W${n.token - 100}` : String(n.token).padStart(2, "0")}</span>
                <span className="text-right">
                  <span className={cx("block text-[1.6vh] font-semibold uppercase tracking-wider", i === 0 ? "text-brand-800" : "text-white/50")}>{i === 0 ? "Next · please be ready" : n.here ? "Here" : "Expected"}</span>
                  <span className="num text-[2.8vh] font-bold">{time12(n.eta)}</span>
                </span>
              </li>
            ))}
            {q && q.next.length === 0 && <li className="py-[6vh] text-center text-[2.4vh] text-white/40">No one waiting</li>}
          </ol>
        </section>
      </main>

      {/* check-in strip */}
      <footer className="flex items-center gap-[2vw] border-t border-white/10 bg-black/20 px-[3vw] py-[2vh]">
        {origin && <QR value={checkinUrl} size={110} className="shrink-0 overflow-hidden rounded-xl" />}
        <div>
          <div className="display text-[3vh] font-bold">No booking? Scan to join the line.</div>
          <div className="text-[1.9vh] text-white/60">Booked already? Scan to check in, then wait from anywhere. Your phone tells you when it&apos;s your turn.</div>
        </div>
        <div className="ml-auto text-right text-[1.6vh] text-white/40">
          Avg consult <span className="num font-bold text-white/70">{q?.avg_consult_minutes ?? "-"} min</span>
          <br />
          Seen today <span className="num font-bold text-white/70">{q?.done ?? 0}</span>
        </div>
      </footer>
    </div>
  );
}
