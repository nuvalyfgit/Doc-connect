// sitemap.xml (task P3-14).
//
// Built from the live directory so a newly verified doctor becomes discoverable without
// anyone remembering to update a list. Only verified, bookable doctors are returned by
// /api/doctors, which is exactly who should be in a sitemap.

import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/seo";
import { serverGet } from "@/lib/server-api";

type Row = { id: number; slug: string | null };
type Specialty = { slug: string };
type City = { city: string; localities: string[] };

// Revalidated hourly: new doctors appear within the hour, and the backend is not asked
// for the whole directory on every crawler hit.
const REVALIDATE = 3600;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const now = new Date();

  const statics: MetadataRoute.Sitemap = [
    { url: `${SITE_URL}/`, lastModified: now, changeFrequency: "daily", priority: 1 },
    { url: `${SITE_URL}/doctors`, lastModified: now, changeFrequency: "daily", priority: 0.9 },
  ];

  // Every fetch falls back to an empty list: a sitemap missing entries is a minor SEO
  // problem, while a build or a 500 from an unreachable backend is a real one.
  const [doctors, specialties, cities] = await Promise.all([
    serverGet<{ results: Row[] }>("/api/doctors?limit=100", { results: [] }, REVALIDATE),
    serverGet<Specialty[]>("/api/specialties", [], REVALIDATE),
    serverGet<City[]>("/api/cities", [], REVALIDATE),
  ]);

  const specialtyPages: MetadataRoute.Sitemap = specialties.map((s) => ({
    url: `${SITE_URL}/doctors?specialty=${encodeURIComponent(s.slug)}`,
    lastModified: now,
    changeFrequency: "daily",
    priority: 0.8,
  }));

  // "dermatologist in Baner" is how people actually search, so the specialty-by-city
  // combinations are the pages worth having indexed.
  const cityPages: MetadataRoute.Sitemap = cities.flatMap((c) =>
    specialties.slice(0, 10).map((s) => ({
      url: `${SITE_URL}/doctors?specialty=${encodeURIComponent(s.slug)}&city=${encodeURIComponent(c.city)}`,
      lastModified: now,
      changeFrequency: "weekly" as const,
      priority: 0.6,
    })),
  );

  const doctorPages: MetadataRoute.Sitemap = (doctors.results ?? []).flatMap((d) => {
    const pages: MetadataRoute.Sitemap = [
      {
        url: `${SITE_URL}/doctors/${d.id}`,
        lastModified: now,
        changeFrequency: "weekly",
        priority: 0.8,
      },
    ];
    if (d.slug) {
      // The doctor's own commission-free link. Lower priority than the directory page
      // so the two do not compete for the same query.
      pages.push({
        url: `${SITE_URL}/dr/${d.slug}`,
        lastModified: now,
        changeFrequency: "weekly",
        priority: 0.7,
      });
    }
    return pages;
  });

  return [...statics, ...specialtyPages, ...doctorPages, ...cityPages];
}
