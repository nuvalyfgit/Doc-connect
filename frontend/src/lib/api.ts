export class ApiError extends Error {
  /**
   * `code` is set when the backend answers with a structured detail, such as
   * `{ code: "mfa_enrolment_required", message: "..." }`, so callers can branch on a
   * stable identifier while users still see the sentence.
   */
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

/** The machine-readable code from a structured `detail`, if there is one. */
function codeFrom(body: unknown): string | undefined {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (d && typeof d === "object" && !Array.isArray(d) && typeof (d as { code?: unknown }).code === "string") {
      return (d as { code: string }).code;
    }
  }
  return undefined;
}

function messageFrom(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (d && typeof d === "object" && !Array.isArray(d) && typeof (d as { message?: unknown }).message === "string") {
      return (d as { message: string }).message;
    }
    if (Array.isArray(d) && d[0]?.msg) {
      const loc = Array.isArray(d[0].loc) ? d[0].loc.at(-1) : "";
      return `${loc ? `${loc}: ` : ""}${String(d[0].msg).replace(/^Value error, /, "")}`;
    }
  }
  return fallback;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(path, {
    credentials: "include",
    ...rest,
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  const text = await res.text();
  const body = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, messageFrom(body, `Something went wrong (${res.status})`), codeFrom(body));
  return body as T;
}

export const post = <T,>(path: string, json?: unknown) => api<T>(path, { method: "POST", json: json ?? {} });
export const put = <T,>(path: string, json?: unknown) => api<T>(path, { method: "PUT", json });
export const patch = <T,>(path: string, json?: unknown) => api<T>(path, { method: "PATCH", json });
export const del = <T,>(path: string) => api<T>(path, { method: "DELETE" });

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "" && v !== false) p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}
