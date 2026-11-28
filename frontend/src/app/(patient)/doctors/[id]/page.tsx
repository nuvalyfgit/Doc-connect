// A doctor's profile in the directory.
//
// Task P3-14. Same reasoning as /dr/[slug]: this was a client component and therefore
// invisible to search. Organic search for "<specialty> in <locality>" is how a doctor
// marketplace acquires patients, so these pages have to carry a real title, a
// description worth clicking, and Physician structured data.

import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { doctorJsonLd, doctorMetadata, jsonLdScript, type SeoDoctor } from "@/lib/seo";
import { serverGet } from "@/lib/server-api";
import DoctorProfile from "./profile";

type Params = { params: Promise<{ id: string }> };

async function getDoctor(id: string): Promise<SeoDoctor | null> {
  if (!/^\d+$/.test(id)) return null;
  return await serverGet<SeoDoctor | null>(`/api/doctors/${id}`, null, 300);
}

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { id } = await params;
  const doctor = await getDoctor(id);
  if (!doctor) {
    return { title: "Doctor not found", robots: { index: false, follow: false } };
  }
  return doctorMetadata(doctor, `/doctors/${id}`);
}

export default async function Page({ params }: Params) {
  const { id } = await params;
  const doctor = await getDoctor(id);
  if (!doctor) notFound();

  return (
    <>
      <script
        type="application/ld+json"
         
        dangerouslySetInnerHTML={{ __html: jsonLdScript(doctorJsonLd(doctor, `/doctors/${id}`)) }}
      />
      <DoctorProfile />
    </>
  );
}
