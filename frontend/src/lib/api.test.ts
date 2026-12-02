// Task P1-09. The API client turns every backend failure into what the user sees, so
// its error handling is worth testing — particularly the FastAPI validation shape,
// which is a nested array rather than a string.

import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, del, patch, post, put, qs } from "./api";

function mockFetch(body: unknown, init: { status?: number; text?: string } = {}) {
  const status = init.status ?? 200;
  const text = init.text ?? (body === undefined ? "" : JSON.stringify(body));
  const spy = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    text: () => Promise.resolve(text),
  });
  vi.stubGlobal("fetch", spy);
  return spy;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("qs", () => {
  it("drops empty, null, undefined and false so they never reach the API", () => {
    // These would otherwise become ?city=&mode=false and be read as real filters.
    expect(qs({ q: "skin", city: "", mode: undefined, video: false, page: 0 })).toBe(
      "?q=skin&page=0",
    );
  });

  it("keeps a zero, which is a real value", () => {
    expect(qs({ max_fee: 0 })).toBe("?max_fee=0");
  });

  it("returns an empty string when nothing survives, not a bare '?'", () => {
    expect(qs({ a: "", b: null })).toBe("");
  });

  it("percent-encodes so a symptom search cannot break the URL", () => {
    expect(qs({ q: "tooth & gum pain" })).toBe("?q=tooth+%26+gum+pain");
  });
});

describe("api", () => {
  it("sends cookies, which is how every portal authenticates", async () => {
    const spy = mockFetch({ ok: true });
    await api("/api/health");
    expect(spy.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("sets the JSON content type only when there is a body", async () => {
    const spy = mockFetch({ ok: true });
    await api("/api/x", { json: { a: 1 } });
    const [, init] = spy.mock.calls[0];
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe('{"a":1}');

    mockFetch({ ok: true });
    await api("/api/x");
    expect((globalThis.fetch as never as ReturnType<typeof vi.fn>).mock.calls[0][1].headers).toEqual(
      {},
    );
  });

  it("returns null for an empty body rather than throwing on JSON.parse", async () => {
    mockFetch(undefined, { text: "" });
    await expect(api("/api/auth/patient/logout")).resolves.toBeNull();
  });

  it("surfaces FastAPI's plain string detail", async () => {
    mockFetch({ detail: "That slot was just taken. Pick another one." }, { status: 409 });
    await expect(api("/api/patient/appointments")).rejects.toMatchObject({
      status: 409,
      message: "That slot was just taken. Pick another one.",
    });
  });

  it("unwraps FastAPI's nested validation detail into something readable", async () => {
    // 422 bodies are [{loc, msg, type}], so without this the user would see
    // "[object Object]".
    mockFetch(
      { detail: [{ loc: ["body", "email"], msg: "value is not a valid email address" }] },
      { status: 422 },
    );
    await expect(api("/api/auth/patient/register")).rejects.toMatchObject({
      status: 422,
      message: "email: value is not a valid email address",
    });
  });

  it("strips pydantic's 'Value error, ' prefix", async () => {
    mockFetch(
      { detail: [{ loc: ["body", "code"], msg: "Value error, that code isn't right" }] },
      { status: 422 },
    );
    await expect(api("/api/x")).rejects.toMatchObject({
      message: "code: that code isn't right",
    });
  });

  it("falls back to a readable message when the body is not JSON at all", async () => {
    // A proxy timeout or gateway error returns HTML, and the user still needs words.
    mockFetch(undefined, { status: 502, text: "" });
    await expect(api("/api/x")).rejects.toMatchObject({
      status: 502,
      message: "Something went wrong (502)",
    });
  });

  it("throws ApiError so callers can branch on status", async () => {
    mockFetch({ detail: "Please sign in" }, { status: 401 });
    const err = (await api("/api/patient/appointments").catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(401);
  });

  it("reads a structured detail: the sentence for people, the code for the caller", async () => {
    // How the backend says an administrator must finish setting up MFA (SEC-01). Before
    // ApiError carried a code this surfaced as "Something went wrong (403)".
    mockFetch(
      { detail: { code: "mfa_enrolment_required", message: "Set up your authenticator app to continue." } },
      { status: 403 },
    );
    const err = (await api("/api/admin/patients").catch((e) => e)) as ApiError;
    expect(err.status).toBe(403);
    expect(err.code).toBe("mfa_enrolment_required");
    expect(err.message).toBe("Set up your authenticator app to continue.");
  });

  it("leaves code undefined for an ordinary string detail", async () => {
    mockFetch({ detail: "Please sign in" }, { status: 401 });
    const err = (await api("/api/x").catch((e) => e)) as ApiError;
    expect(err.code).toBeUndefined();
    expect(err.message).toBe("Please sign in");
  });
});

describe("verb helpers", () => {
  it.each([
    ["post", post, "POST"],
    ["put", put, "PUT"],
    ["patch", patch, "PATCH"],
  ] as const)("%s uses %s and serialises its body", async (_name, fn, method) => {
    const spy = mockFetch({ ok: true });
    await fn("/api/x", { a: 1 });
    expect(spy.mock.calls[0][1]).toMatchObject({ method, body: '{"a":1}' });
  });

  it("post with no body still sends {} so the API gets valid JSON", async () => {
    const spy = mockFetch({ ok: true });
    await post("/api/doctor/queue/next");
    expect(spy.mock.calls[0][1].body).toBe("{}");
  });

  it("del sends DELETE with no body", async () => {
    const spy = mockFetch({ ok: true });
    await del("/api/patient/waitlist/1");
    expect(spy.mock.calls[0][1].method).toBe("DELETE");
    expect(spy.mock.calls[0][1].body).toBeUndefined();
  });
});
