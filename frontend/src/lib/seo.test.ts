// Task P3-14. Structured data is easy to get subtly wrong and impossible to notice:
// a page looks fine, and the rich result just never appears. These pin the parts that
// matter — and the one claim that must never be made without evidence behind it.

import { describe, expect, it } from "vitest";
import {
  type SeoDoctor,
  doctorDescription,
  doctorJsonLd,
  doctorMetadata,
  jsonLdScript,
  organisationJsonLd,
} from "./seo";

function doctor(overrides: Partial<SeoDoctor> = {}): SeoDoctor {
  return {
    id: 1,
    name: "Dr. Kavya Rao",
    slug: "kavya-rao",
    title: "MBBS, MD (Dermatology)",
    bio: "Believes a good consult starts on time.",
    experience_years: 11,
    gender: "female",
    languages: ["English", "Kannada"],
    rating: 4.7,
    review_count: 179,
    specialty: { name: "Dermatologist", slug: "dermatologist" },
    practices: [
      {
        id: 1,
        mode: "in_clinic",
        fee: 500,
        clinic: {
          name: "Skin & Smile Clinic",
          address: "12, 100 Feet Road",
          locality: "Indiranagar",
          city: "Bengaluru",
        },
      },
      { id: 2, mode: "video", fee: 700, clinic: null },
    ],
    ...overrides,
  };
}

describe("doctorDescription", () => {
  it("leads with the booking intent and says where they are", () => {
    const text = doctorDescription(doctor());
    expect(text).toContain("Dr. Kavya Rao");
    expect(text).toContain("Dermatologist");
    expect(text).toContain("Indiranagar");
    expect(text).toContain("₹500"); // the lowest fee, not an arbitrary one
  });

  it("mentions video only when it is offered", () => {
    expect(doctorDescription(doctor())).toContain("video");
    const clinicOnly = doctor({ practices: [doctor().practices[0]] });
    expect(doctorDescription(clinicOnly)).not.toContain("video");
  });

  it("stays within a length a search result will actually show", () => {
    expect(doctorDescription(doctor()).length).toBeLessThanOrEqual(300);
  });

  it("copes with a doctor who has no clinic and no fee", () => {
    const bare = doctor({
      practices: [{ id: 3, mode: "video", fee: 0, clinic: null }],
      experience_years: 0,
    });
    const text = doctorDescription(bare);
    expect(text).toContain("Dr. Kavya Rao");
    expect(text).not.toContain("undefined");
    expect(text).not.toContain("NaN");
    expect(text).not.toContain("₹");
  });
});

describe("doctorMetadata", () => {
  it("puts the specialty and the locality in the title, which is what people search", () => {
    const meta = doctorMetadata(doctor(), "/dr/kavya-rao");
    expect(meta.title).toBe("Dr. Kavya Rao — Dermatologist in Indiranagar");
  });

  it("falls back to the city when there is no locality", () => {
    const d = doctor();
    d.practices[0].clinic!.locality = "";
    expect(doctorMetadata(d, "/dr/x").title).toContain("Bengaluru");
  });

  it("omits the place entirely for a video-only doctor rather than inventing one", () => {
    const videoOnly = doctor({ practices: [{ id: 2, mode: "video", fee: 700, clinic: null }] });
    expect(doctorMetadata(videoOnly, "/dr/x").title).toBe("Dr. Kavya Rao — Dermatologist");
  });

  it("sets an absolute canonical URL", () => {
    const meta = doctorMetadata(doctor(), "/dr/kavya-rao");
    expect(String(meta.alternates?.canonical)).toMatch(/^https?:\/\/.+\/dr\/kavya-rao$/);
  });
});

describe("doctorJsonLd", () => {
  it("is a Physician carrying the specialty and the fee range", () => {
    const ld = doctorJsonLd(doctor(), "/dr/kavya-rao");
    expect(ld["@type"]).toBe("Physician");
    expect(ld["@context"]).toBe("https://schema.org");
    expect(ld.medicalSpecialty).toBe("Dermatologist");
    expect(ld.priceRange).toBe("₹500–₹700");
  });

  it("includes an aggregate rating only when real reviews back it", () => {
    // Marking up a rating with no reviews behind it invites the structured data to be
    // ignored wholesale — and here it would also simply be untrue.
    expect(doctorJsonLd(doctor(), "/x").aggregateRating).toBeDefined();

    expect(doctorJsonLd(doctor({ rating: null, review_count: 0 }), "/x").aggregateRating)
      .toBeUndefined();
    expect(doctorJsonLd(doctor({ rating: 4.5, review_count: 0 }), "/x").aggregateRating)
      .toBeUndefined();
  });

  it("includes the clinic address, which is what makes a local result possible", () => {
    const ld = doctorJsonLd(doctor(), "/x") as Record<string, Array<Record<string, string>>>;
    expect(ld.address[0].addressLocality).toBe("Indiranagar");
    expect(ld.address[0].addressCountry).toBe("IN");
  });

  it("omits address for a video-only doctor instead of emitting an empty one", () => {
    const videoOnly = doctor({ practices: [{ id: 2, mode: "video", fee: 700, clinic: null }] });
    const ld = doctorJsonLd(videoOnly, "/x");
    expect(ld.address).toBeUndefined();
    expect(ld.location).toBeUndefined();
  });

  it("offers each consultation mode separately with its own price", () => {
    const ld = doctorJsonLd(doctor(), "/x") as Record<string, Array<Record<string, unknown>>>;
    expect(ld.makesOffer).toHaveLength(2);
    expect(ld.makesOffer.map((o) => o.price).sort()).toEqual([500, 700]);
    expect(ld.makesOffer.every((o) => o.priceCurrency === "INR")).toBe(true);
  });
});

describe("organisationJsonLd", () => {
  it("describes the brand as a medical organisation serving India", () => {
    const ld = organisationJsonLd() as Record<string, Record<string, string>>;
    expect(ld["@type"]).toBe("MedicalOrganization");
    expect(ld.areaServed.name).toBe("India");
  });
});

describe("jsonLdScript", () => {
  it("escapes < so a stray </script> in any field cannot close the tag early", () => {
    // Doctor bios and clinic names are user-supplied, so this is the XSS path.
    const out = jsonLdScript({ name: "</script><img src=x onerror=alert(1)>" });
    expect(out).not.toContain("</script>");
    expect(out).toContain("\\u003c");
  });

  it("still produces valid JSON after escaping", () => {
    const out = jsonLdScript(doctorJsonLd(doctor(), "/x"));
    expect(JSON.parse(out.replace(/\\u003c/g, "<"))["@type"]).toBe("Physician");
  });
});
