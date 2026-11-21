"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Check, Copy, Download, ExternalLink, MessageCircle, Monitor, Printer, QrCode, Users } from "lucide-react";
import { DoctorPage } from "@/components/doctor/shell";
import { downloadQR, QR, useOrigin } from "@/components/qr";
import { PageLoader } from "@/components/ui";
import { api } from "@/lib/api";
import { rupees } from "@/lib/format";
import type { Doctor, Practice } from "@/lib/types";

type Me = Doctor & { practices: Practice[]; commission_pct: number };
type Stats = { by_channel_month: Record<string, { visits: number; fees: number; commission: number }>; month_commission: number };

function CopyField({ value }: { value: string }) {
  const [ok, setOk] = useState(false);
  return (
    <div className="flex items-center gap-2 rounded-2xl border border-line bg-white p-1.5 pl-4">
      <span className="num min-w-0 flex-1 truncate text-sm font-semibold">{value}</span>
      <button
        onClick={() => { navigator.clipboard?.writeText(value); setOk(true); setTimeout(() => setOk(false), 1600); }}
        className="btn btn-ink btn-sm"
      >
        {ok ? <><Check className="size-4 text-lime" /> Copied</> : <><Copy className="size-4" /> Copy</>}
      </button>
    </div>
  );
}

export default function Tools() {
  const origin = useOrigin();
  const { data: me } = useQuery({ queryKey: ["doctor-me"], queryFn: () => api<Me>("/api/doctor/me") });
  const { data: st } = useQuery({ queryKey: ["doctor-stats"], queryFn: () => api<Stats>("/api/doctor/stats") });
  if (!me || !origin) return <PageLoader />;

  const link = me.slug ? `${origin}/dr/${me.slug}` : "";
  const ch = st?.by_channel_month ?? {};
  const viaLink = ch.doctor_link ?? { visits: 0, fees: 0, commission: 0 };
  const viaClinic = ch.clinic ?? { visits: 0, fees: 0, commission: 0 };
  const saved = Math.round(((viaLink.fees + viaClinic.fees) * me.commission_pct) / 100);
  const clinics = me.practices.filter((p) => p.mode === "in_clinic");
  const wa = `https://wa.me/?text=${encodeURIComponent(`Book your visit with ${me.name} here: ${link}`)}`;

  return (
    <DoctorPage title="Clinic tools" eyebrow="Your link, your queue, your patients">
      <div className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
        {/* own link */}
        <section className="relative overflow-hidden rounded-2xl bg-brand-900 p-7 text-white">
          <div className="dot-grid-dark absolute inset-0 opacity-60" />
          <div className="relative grid gap-7 md:grid-cols-[minmax(0,1fr)_auto]">
            <div className="min-w-0">
              <div className="eyebrow text-lime">Your booking link · 0% commission</div>
              <h2 className="display mt-3 text-4xl font-extrabold">Patients you bring are yours.</h2>
              <p className="mt-3 max-w-md text-white/70">
                Put this link on your Instagram bio, Google profile and WhatsApp status. Patients see only you, never other doctors,
                and every booking through it is commission-free. Marketplace bookings are {me.commission_pct}%.
              </p>
              {link ? (
                <div className="mt-6 space-y-3 text-ink">
                  <CopyField value={link} />
                  <div className="flex flex-wrap gap-2">
                    <a href={link} target="_blank" rel="noreferrer" className="btn btn-sm border border-white/20 text-white hover:bg-white/10"><ExternalLink className="size-4" /> Preview</a>
                    <a href={wa} target="_blank" rel="noreferrer" className="btn btn-lime btn-sm"><MessageCircle className="size-4" /> Share on WhatsApp</a>
                    <button onClick={() => downloadQR(link, `${me.slug}-booking-qr.png`)} className="btn btn-sm border border-white/20 text-white hover:bg-white/10"><Download className="size-4" /> QR as PNG</button>
                  </div>
                </div>
              ) : (
                <p className="mt-6 text-white/60">Your link appears once your profile is set up.</p>
              )}
            </div>
            {link && (
              <div className="self-center rounded-xl bg-white p-3">
                <QR value={link} size={168} />
              </div>
            )}
          </div>
          <div className="relative mt-8 grid grid-cols-3 gap-3 border-t border-white/10 pt-6">
            <div><div className="eyebrow text-white/50">Via your link</div><div className="num mt-1 text-2xl font-bold">{viaLink.visits}</div><div className="text-xs text-white/50">visits this month</div></div>
            <div><div className="eyebrow text-white/50">Walk-ins & QR</div><div className="num mt-1 text-2xl font-bold">{viaClinic.visits}</div><div className="text-xs text-white/50">also 0%</div></div>
            <div><div className="eyebrow text-white/50">You kept</div><div className="num mt-1 text-2xl font-bold text-lime">{rupees(saved)}</div><div className="text-xs text-white/50">vs. marketplace rate</div></div>
          </div>
        </section>

        <div className="space-y-6">
          {/* TV + poster */}
          {clinics.map((p) => (
            <section key={p.id} className="rounded-2xl border border-line bg-white p-6">
              <div className="eyebrow text-brand">{p.clinic?.name}</div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <a href={`/tv/${p.id}`} target="_blank" rel="noreferrer" className="group rounded-2xl bg-mint-50 p-4 transition hover:bg-mint-100">
                  <Monitor className="size-6 text-brand" />
                  <div className="mt-3 font-bold">Waiting-room TV</div>
                  <div className="text-sm text-ink-3">Open on the clinic TV, press full screen. Token numbers only, no names.</div>
                </a>
                <Link href={`/poster/${p.id}`} target="_blank" className="group rounded-2xl bg-mint-50 p-4 transition hover:bg-mint-100">
                  <Printer className="size-6 text-brand" />
                  <div className="mt-3 font-bold">Check-in poster</div>
                  <div className="text-sm text-ink-3">Print and stick at the door. Patients scan to check in or join as walk-ins.</div>
                </Link>
              </div>
              <div className="mt-3"><CopyField value={`${origin}/tv/${p.id}`} /></div>
            </section>
          ))}
          {!clinics.length && (
            <section className="rounded-2xl border border-line bg-white p-6 text-ink-3">
              <QrCode className="size-6 text-brand" />
              <p className="mt-2">TV screen and check-in QR appear once you&apos;re attached to a clinic.</p>
            </section>
          )}

          {/* export */}
          <section className="rounded-2xl border border-dashed border-brand p-6">
            <div className="flex items-center gap-2 font-bold"><Users className="size-5 text-brand" /> Your patient list, any time</div>
            <p className="mt-1 text-sm text-ink-3">Every patient you&apos;ve seen, with contact details, as a spreadsheet. No lock-in.</p>
            <a href="/api/doctor/patients/export" className="btn btn-primary btn-sm mt-4"><Download className="size-4" /> Download CSV</a>
          </section>
        </div>
      </div>
    </DoctorPage>
  );
}
