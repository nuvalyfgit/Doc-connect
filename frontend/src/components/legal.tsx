import Link from "next/link";

/**
 * Whether the legal pages are still drafts awaiting review by counsel. While true, every
 * legal page carries a banner saying so. Set to false only once a lawyer has approved
 * the text and the bracketed placeholders ([Company legal name] …) are filled in.
 */
export const LEGAL_DRAFT = true;

export const LEGAL_PAGES = [
  { href: "/legal/terms", label: "Terms of use" },
  { href: "/legal/privacy", label: "Privacy notice" },
  { href: "/legal/doctor-terms", label: "Doctor terms" },
] as const;

export function LegalPage({ title, updated, children }: { title: string; updated: string; children: React.ReactNode }) {
  return (
    <article className="mx-auto max-w-3xl px-4 py-14 sm:px-6">
      {LEGAL_DRAFT && (
        <div role="note" className="mb-8 rounded-xl border border-warn bg-[#fffbeb] px-4 py-3 text-sm text-ink-2">
          <b>Draft.</b> This document is pending legal review and is not yet final. Text in
          [square brackets] is still to be filled in.
        </div>
      )}
      <h1 className="display text-5xl font-bold">{title}</h1>
      <p className="mt-3 text-sm text-ink-3">Last updated {updated}</p>
      <div className="legal mt-10 space-y-4 text-[15px] leading-relaxed text-ink-2 [&_h2]:display [&_h2]:mt-10 [&_h2]:text-2xl [&_h2]:font-bold [&_h2]:text-ink [&_li]:ml-5 [&_li]:list-disc [&_li]:pl-1 [&_ul]:space-y-1.5">
        {children}
      </div>
      <nav className="mt-14 flex flex-wrap gap-4 border-t border-line pt-6 text-sm">
        {LEGAL_PAGES.map((p) => (
          <Link key={p.href} href={p.href} className="font-semibold text-brand underline-offset-4 hover:underline">
            {p.label}
          </Link>
        ))}
      </nav>
    </article>
  );
}
