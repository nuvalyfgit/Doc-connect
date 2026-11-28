"use client";

import Image from "next/image";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense } from "react";
import { DoctorBooking } from "@/components/patient/doctor-booking";
import { Avatar, PageLoader } from "@/components/ui";
import { useMe } from "@/lib/session";

/** The doctor's own booking page (their link / QR / Instagram bio).
 *  No search, no other doctors, zero commission on every booking made here. */
function OwnLink() {
  const { slug } = useParams<{ slug: string }>();
  const { data: me } = useMe("patient");
  return (
    <>
      <header className="sticky top-0 z-40 border-b border-line/70 bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="eyebrow text-ink-3">Book directly</div>
          {me ? (
            <Link href="/appointments" className="flex items-center gap-2 rounded-full py-1 pl-1 pr-3 text-sm font-semibold hover:bg-mint-50">
              <Avatar name={me.full_name} size={30} /> My visits
            </Link>
          ) : (
            <Link href={`/login?next=/dr/${slug}`} className="btn btn-ghost btn-sm">Sign in</Link>
          )}
        </div>
      </header>
      <DoctorBooking lookup={`/api/dr/${slug}`} via="doctor_link" standalone />
      <footer className="mt-16 border-t border-line py-8">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-3 px-4 text-sm text-ink-3">
          Booking powered by
          <Link href="/"><Image src="/brand/nuvalyf-on-light.png" alt="NuvaLyf" width={319} height={93} className="h-6 w-auto" /></Link>
          DocConnect
        </div>
      </footer>
    </>
  );
}

export default function OwnLinkPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <OwnLink />
    </Suspense>
  );
}
