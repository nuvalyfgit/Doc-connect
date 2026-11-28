import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { Providers } from "@/components/providers";
import { SITE_NAME, SITE_URL, jsonLdScript, organisationJsonLd } from "@/lib/seo";

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "600", "700", "800"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  // metadataBase is what makes canonical URLs and Open Graph images absolute. Without
  // it Next emits relative URLs, which crawlers and social previews ignore (task P3-14).
  metadataBase: new URL(SITE_URL),
  title: { default: `${SITE_NAME} — book doctors without the wait`, template: `%s · NuvaLyf` },
  description:
    "Book verified doctors in clinic or on video across India. Watch your place in the queue live, and leave home at the right time.",
  applicationName: SITE_NAME,
  keywords: [
    "book doctor appointment",
    "doctor near me",
    "online doctor consultation India",
    "clinic queue",
    "video consultation",
  ],
  authors: [{ name: SITE_NAME }],
  alternates: { canonical: "/" },
  openGraph: {
    type: "website",
    siteName: SITE_NAME,
    locale: "en_IN",
    url: SITE_URL,
    title: `${SITE_NAME} — book doctors without the wait`,
    description:
      "Book verified doctors in clinic or on video, and watch your place in the queue live.",
  },
  twitter: { card: "summary_large_image" },
  robots: {
    index: true,
    follow: true,
    // Let Google show a useful snippet rather than truncating it to nothing.
    googleBot: { index: true, follow: true, "max-snippet": -1, "max-image-preview": "large" },
  },
  // India-only product, so there is no point advertising other regions.
  category: "health",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN" className={inter.variable}>
      <head>
        {/* Organisation markup, so the brand resolves as an entity rather than a
            string that happens to appear on a page (task P3-14). */}
        <script
          type="application/ld+json"
           
          dangerouslySetInnerHTML={{ __html: jsonLdScript(organisationJsonLd()) }}
        />
      </head>
      <body className="min-h-dvh">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
