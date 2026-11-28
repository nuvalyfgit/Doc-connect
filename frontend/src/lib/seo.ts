// SEO helpers (task P3-14).
//
// Search was the one acquisition channel with nothing behind it: no robots.txt, no
// sitemap, no per-page titles, and no structured data. For a doctor marketplace that
// matters more than almost anything else in the product — "dermatologist in Baner" is
// how patients arrive, and it is the whole of Practo's moat.
//
// Everything here is server-side only. The doctor pages were client components, so
// they rendered an empty shell to a crawler; they are now wrapped in server components
// that emit a real title, description and JSON-LD.

import type { Metadata } from "next";

/** Canonical origin. Set NEXT_PUBLIC_SITE_URL in production, or canonical URLs and the
 *  sitemap will point at localhost. */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000").replace(
  /\/+$/,
  "",
);

export const SITE_NAME = "NuvaLyf DocConnect";

export type SeoDoctor = {
  id: number;
  name: string;
  slug: string | null;
  title: string;
  bio: string;
  experience_years: number;
  gender: string | null;
  languages?: string[];
  rating: number | null;
  review_count: number;
  specialty: { name: string; slug: string };
  practices: {
    id: number;
    mode: string;
    fee: number;
    clinic: { name: string; address: string; locality: string; city: string } | null;
  }[];
};

function cities(doctor: SeoDoctor): string[] {
  return [
    ...new Set(doctor.practices.map((p) => p.clinic?.city).filter((c): c is string => !!c)),
  ];
}

function localities(doctor: SeoDoctor): string[] {
  return [
    ...new Set(doctor.practices.map((p) => p.clinic?.locality).filter((l): l is string => !!l)),
  ];
}

/** One sentence a search result can show. Built from where and how they practise,
 *  because "Dr X, Dermatologist" alone tells a searcher nothing they did not type. */
export function doctorDescription(doctor: SeoDoctor): string {
  const where = localities(doctor).concat(cities(doctor));
  const place = where.length ? ` in ${[...new Set(where)].slice(0, 2).join(", ")}` : "";
  const video = doctor.practices.some((p) => p.mode === "video");
  const fees = doctor.practices.map((p) => p.fee).filter((f) => f > 0);
  const from = fees.length ? ` Consultation from ₹${Math.min(...fees)}.` : "";
  const years = doctor.experience_years
    ? `${doctor.experience_years} years' experience. `
    : "";

  return (
    `Book ${doctor.name}, ${doctor.specialty.name}${place}. ` +
    years +
    (video ? "Available in clinic and on video. " : "") +
    `See live queue times before you leave home.${from}`
  ).slice(0, 300);
}

export function doctorMetadata(doctor: SeoDoctor, path: string): Metadata {
  const where = localities(doctor)[0] ?? cities(doctor)[0];
  const title = where
    ? `${doctor.name} — ${doctor.specialty.name} in ${where}`
    : `${doctor.name} — ${doctor.specialty.name}`;
  const description = doctorDescription(doctor);

  return {
    title,
    description,
    alternates: { canonical: `${SITE_URL}${path}` },
    openGraph: {
      title,
      description,
      url: `${SITE_URL}${path}`,
      siteName: SITE_NAME,
      type: "profile",
      locale: "en_IN",
    },
    twitter: { card: "summary", title, description },
    other: { "profile:first_name": doctor.name.replace(/^Dr\.?\s+/i, "") },
  };
}

/**
 * Schema.org `Physician` for a doctor profile.
 *
 * `Physician` is a `MedicalBusiness`, which is what lets a result carry the specialty,
 * the clinic address and the fee range. Ratings are only included when there are real
 * reviews behind them — marking up an aggregate rating with no reviews is the kind of
 * thing that gets structured data ignored altogether, and here it would also be a lie.
 */
export function doctorJsonLd(doctor: SeoDoctor, path: string): Record<string, unknown> {
  const clinics = doctor.practices
    .map((p) => p.clinic)
    .filter((c): c is NonNullable<typeof c> => !!c);

  const fees = doctor.practices.map((p) => p.fee).filter((f) => f > 0);

  return {
    "@context": "https://schema.org",
    "@type": "Physician",
    "@id": `${SITE_URL}${path}`,
    name: doctor.name,
    url: `${SITE_URL}${path}`,
    description: doctorDescription(doctor),
    medicalSpecialty: doctor.specialty.name,
    ...(doctor.title ? { honorificSuffix: doctor.title } : {}),
    ...(doctor.languages?.length ? { knowsLanguage: doctor.languages } : {}),
    ...(clinics.length
      ? {
          address: clinics.map((c) => ({
            "@type": "PostalAddress",
            streetAddress: c.address,
            addressLocality: c.locality || c.city,
            addressRegion: c.city,
            addressCountry: "IN",
          })),
          location: clinics.map((c) => ({
            "@type": "MedicalClinic",
            name: c.name,
            address: {
              "@type": "PostalAddress",
              streetAddress: c.address,
              addressLocality: c.locality || c.city,
              addressRegion: c.city,
              addressCountry: "IN",
            },
          })),
        }
      : {}),
    ...(fees.length
      ? {
          priceRange: `₹${Math.min(...fees)}–₹${Math.max(...fees)}`,
          makesOffer: doctor.practices.map((p) => ({
            "@type": "Offer",
            itemOffered: {
              "@type": "Service",
              name:
                p.mode === "video"
                  ? `Online consultation — ${doctor.specialty.name}`
                  : `In-clinic consultation — ${doctor.specialty.name}`,
            },
            price: p.fee,
            priceCurrency: "INR",
          })),
        }
      : {}),
    // Only with real reviews behind it (see note above).
    ...(doctor.rating && doctor.review_count > 0
      ? {
          aggregateRating: {
            "@type": "AggregateRating",
            ratingValue: doctor.rating,
            reviewCount: doctor.review_count,
            bestRating: 5,
            worstRating: 1,
          },
        }
      : {}),
    potentialAction: {
      "@type": "ReserveAction",
      target: {
        "@type": "EntryPoint",
        urlTemplate: `${SITE_URL}${path}`,
        actionPlatform: ["http://schema.org/DesktopWebPlatform", "http://schema.org/MobileWebPlatform"],
      },
      result: { "@type": "Reservation", name: "Doctor appointment" },
    },
  };
}

/** Organisation markup for the home page, so the brand resolves as an entity. */
export function organisationJsonLd(): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@type": "MedicalOrganization",
    name: SITE_NAME,
    url: SITE_URL,
    description:
      "Book verified doctors in clinic or on video across India, and watch your place in the queue live.",
    areaServed: { "@type": "Country", name: "India" },
    potentialAction: {
      "@type": "SearchAction",
      target: { "@type": "EntryPoint", urlTemplate: `${SITE_URL}/doctors?q={search_term_string}` },
      "query-input": "required name=search_term_string",
    },
  };
}

/** Renders JSON-LD. Next dedupes identical script tags, and this is the documented way
 *  to emit structured data from the App Router. */
export function jsonLdScript(data: Record<string, unknown>): string {
  // Escaping `<` prevents a `</script>` inside any field from closing the tag early.
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
