// robots.txt (task P3-14). There was none, so crawlers had no guidance at all and the
// three portals were as crawlable as the public pages.

import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/seo";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: "/",
        disallow: [
          // The portals: all behind auth, nothing for a crawler, and indexing a login
          // page competes with the pages that should rank.
          "/doctor/",
          "/admin/",
          "/appointments/",
          "/login",
          "/signup",
          // Single-use and clinic-local URLs. /confirm carries a reception token, and
          // the TV, poster and check-in screens are for one room, not the open web.
          "/confirm/",
          "/tv/",
          "/poster/",
          "/checkin/",
          "/verify-email/",
          "/api/",
        ],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
