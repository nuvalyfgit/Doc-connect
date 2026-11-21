// Server-side fetch to the FastAPI backend, used by pages rendered on the
// server (home page, doctor sign-up). It must never break a build or a page:
// the backend may be asleep (Render free tier), unreachable, or answer with an
// error object. Any of those returns the fallback instead.

const API = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "").replace(/\/api$/, "");

export async function serverGet<T>(path: string, fallback: T, revalidate = 300): Promise<T> {
  try {
    const r = await fetch(`${API}${path}`, { next: { revalidate }, signal: AbortSignal.timeout(8000) });
    if (!r.ok) return fallback;
    const body: unknown = await r.json();
    // A list was expected but something else came back (e.g. {"detail": ...}).
    if (Array.isArray(fallback) !== Array.isArray(body)) return fallback;
    if (body === null || typeof body !== "object") return fallback;
    return body as T;
  } catch {
    return fallback;
  }
}
