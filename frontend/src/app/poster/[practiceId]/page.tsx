"use client";

import { useQuery } from "@tanstack/react-query";
import Image from "next/image";
import { useParams } from "next/navigation";
import { Printer } from "lucide-react";
import { QR, useOrigin } from "@/components/qr";
import { PageLoader } from "@/components/ui";
import { api } from "@/lib/api";
import type { ClinicQueue } from "@/lib/types";

/** A5/A4 door poster. Print from the browser. */
export default function Poster() {
  const { practiceId } = useParams<{ practiceId: string }>();
  const origin = useOrigin();
  const { data: q } = useQuery({ queryKey: ["tv", practiceId], queryFn: () => api<ClinicQueue>(`/api/clinic-queue/${practiceId}`) });
  if (!q || !origin) return <PageLoader />;

  return (
    <div className="min-h-dvh bg-mint-50 py-10 print:bg-white print:py-0">
      <div className="mx-auto mb-6 flex max-w-[620px] justify-end print:hidden">
        <button onClick={() => window.print()} className="btn btn-primary"><Printer className="size-4" /> Print poster</button>
      </div>
      <article className="mx-auto flex max-w-[620px] flex-col items-center rounded-2xl border-[2px] border-line bg-white px-10 py-12 text-center print:rounded-none print:border-0">
        <Image src="/brand/nuvalyf-on-light.png" alt="NuvaLyf" width={319} height={93} className="h-10 w-auto" />
        <div className="eyebrow mt-8 text-brand">{q.practice.clinic?.name}</div>
        <h1 className="display mt-3 text-6xl font-extrabold leading-[0.95]">Skip the<br />waiting room.</h1>
        <p className="mt-4 max-w-sm text-lg text-ink-2">Scan to check in or get a walk-in token. Then wait anywhere, your phone tells you when it&apos;s your turn.</p>
        <div className="mt-8 rounded-2xl border-[2px] border-line p-4 shadow-[8px_8px_0_0_var(--color-brand)]">
          <QR value={`${origin}/checkin/${practiceId}`} size={260} />
        </div>
        <div className="mt-8 grid w-full grid-cols-3 gap-3 text-left">
          {[["1", "Scan"], ["2", "Get your token"], ["3", "Walk in when called"]].map(([n, t]) => (
            <div key={n} className="rounded-2xl bg-mint-50 p-3">
              <div className="display text-3xl font-extrabold text-brand">{n}</div>
              <div className="text-sm font-bold">{t}</div>
            </div>
          ))}
        </div>
        <div className="mt-8 text-sm text-ink-3">{q.doctor.name} · {q.doctor.specialty}</div>
      </article>
    </div>
  );
}
