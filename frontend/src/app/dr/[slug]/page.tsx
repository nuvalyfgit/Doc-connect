// The doctor's own booking page (their link / QR / Instagram bio).
//
// Task P3-14: this was a client component, so a crawler saw an empty shell — no title,
// no description, no structured data. It is now a server component that fetches the
// doctor, emits real metadata and Physician JSON-LD, and renders the interactive half
// underneath. The page a doctor shares is the one most likely to be linked to, so it
// is the one that most needs to be indexable.

import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { doctorJsonLd, doctorMetadata, jsonLdScript, type SeoDoctor } from "@/lib/seo";
import { serverGet } from "@/lib/server-api";
import OwnLinkPage from "./own-link";

type Params = { params: Promise<{ slug: string }> };

async function getDoctor(slug: string): Promise<SeoDoctor | null> {
  // serverGet never throws and never fails a build: the backend may be asleep on a
  // free tier. A null here costs the page its metadata, not the page itself.
  return await serverGet<SeoDoctor | null>(`/api/dr/${encodeURIComponent(slug)}`, null, 300);
}

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { slug } = await params;
  const doctor = await getDoctor(slug);
  if (!doctor) {
    // Unknown or unverified: no title worth indexing, and no claim that it exists.
    return { title: "Doctor not found", robots: { index: false, follow: false } };
  }
  return doctorMetadata(doctor, `/dr/${slug}`);
}

export default async function Page({ params }: Params) {
  const { slug } = await params;
  const doctor = await getDoctor(slug);
  // The API returns 404 for an unverified or unknown slug, which serverGet turns into
  // the fallback — so this is also what keeps unverified doctors out of search.
  if (!doctor) notFound();

  return (
    <>
      <script
        type="application/ld+json"
         
        dangerouslySetInnerHTML={{ __html: jsonLdScript(doctorJsonLd(doctor, `/dr/${slug}`)) }}
      />
      <OwnLinkPage />
    </>
  );
}
