/**
 * Which patient-header link is the current page.
 *
 * "Video consult" is the doctor search filtered to video (/doctors?mode=video), so the
 * path alone cannot tell it from "Find doctors": comparing paths lit up both, and kept
 * "Video consult" highlighted while the patient was browsing in-clinic doctors
 * (product review 2.2). The search's `mode` decides.
 */
export function activeNav(path: string, mode: string | null): string | null {
  if (path === "/doctors") return mode === "video" ? "/doctors?mode=video" : "/doctors";
  if (path === "/appointments" || path.startsWith("/appointments/")) return "/appointments";
  if (path === "/family") return "/family";
  return null;
}

/**
 * A `?next=` value that is safe to send someone to after signing in: a path on this
 * site. "//evil.example" also starts with "/" but is another site, and a backslash is
 * read as a slash by some browsers, so both are refused.
 */
export function safeNext(next: string | null | undefined): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return null;
  return next;
}

/** `href` with the page to come back to, when there is one worth keeping. */
export function withNext(href: string, next: string | null | undefined): string {
  const safe = safeNext(next);
  return safe ? `${href}?next=${encodeURIComponent(safe)}` : href;
}
