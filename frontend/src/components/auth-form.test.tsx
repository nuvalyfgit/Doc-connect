// @vitest-environment jsdom
//
// The email-code step of sign-up and sign-in, driven the way a person drives it: fill
// the form, submit, read the screen, type the code. fetch is the only thing stubbed,
// so these exercise the real request bodies and the real branching on the answers.

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
const toast = vi.fn();
let search = "";
let googleOn = false;
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(search),
}));
// The password policy is the server's; here it is the staff rule, as for a doctor.
vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: async () => undefined }),
  useQuery: ({ enabled, queryKey }: { enabled?: boolean; queryKey: unknown[] }) =>
    queryKey[0] === "google-signin"
      ? { data: { enabled: googleOn } }
      : { data: enabled === false ? undefined : { min_length: 12, passphrase_length: 16, classes_required: 3 } },
}));
vi.mock("@/components/providers", () => ({ useToast: () => toast }));

import { AuthForm } from "./auth-form";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Call = { url: string; body: Record<string, unknown> };
let calls: Call[] = [];
let answers: { status: number; body: unknown }[] = [];
let root: Root;
let host: HTMLDivElement;

beforeEach(() => {
  calls = [];
  answers = [];
  search = "";
  googleOn = false;
  replace.mockReset();
  toast.mockReset();
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body ?? "{}")) });
    const a = answers.shift();
    if (!a) throw new Error(`unexpected request to ${url}`);
    return new Response(JSON.stringify(a.body), { status: a.status });
  });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const SENT = {
  verification_required: true,
  verification_token: "tok-1234567890abcdefghij",
  sent_to: "k***a@example.com",
  resend_in: 60,
  expires_in: 600,
};

function type(input: HTMLInputElement, value: string) {
  // React tracks the value through the native setter; assigning .value alone is ignored.
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  setter.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

async function submit() {
  const form = host.querySelector("form")!;
  await act(async () => {
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
  // Let the awaited fetch and state updates settle.
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

const input = (name: string) => host.querySelector<HTMLInputElement>(`input[name="${name}"]`)!;

function renderJoin() {
  act(() =>
    root.render(
      <AuthForm dark portal="doctor" mode="register" title="Join" subtitle="s" endpoint="/api/auth/doctor/join" />,
    ),
  );
  act(() => {
    type(input("full_name"), "Kavya Iyer");
    type(input("email"), "kavya@example.com");
    type(input("password"), "Doctor-Passw0rd!x7Qz");
  });
}

describe("AuthForm email code", () => {
  it("asks for the emailed code after sign-up, and only the code opens the portal", async () => {
    renderJoin();
    answers.push({ status: 202, body: SENT });
    await submit();

    expect(calls[0].url).toBe("/api/auth/doctor/join");
    expect(calls[0].body).toMatchObject({ full_name: "Kavya Iyer", email: "kavya@example.com" });
    expect(replace).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Check your email.");
    expect(host.textContent).toContain("k***a@example.com");
    expect(host.textContent).not.toContain("Test mode");

    const button = host.querySelector<HTMLButtonElement>("button:not([type=button])")!;
    act(() => type(input("code"), "12 34-56"));
    expect(input("code").value).toBe("123456"); // digits only
    expect(button.disabled).toBe(false);

    answers.push({ status: 200, body: { user: { full_name: "Dr. Kavya Iyer" }, next: "/doctor/onboarding" } });
    await submit();
    expect(calls[1]).toEqual({
      url: "/api/auth/doctor/email-code/verify",
      body: { verification_token: SENT.verification_token, code: "123456" },
    });
    expect(replace).toHaveBeenCalledWith("/doctor/onboarding");
    expect(toast).toHaveBeenCalledWith("Account created. Welcome, Kavya!"); // review 2.6
  });

  it("states the server's password rule and ticks it off as you type (review 2.3)", () => {
    act(() => root.render(<AuthForm portal="doctor" mode="register" title="Join" subtitle="s" endpoint="/api/auth/doctor/join" />));
    expect(host.textContent).toContain("At least 12 characters");
    expect(host.textContent).not.toContain("At least 8");
    expect(input("password").minLength).toBe(12);
    const ticked = () => host.querySelectorAll("li svg.lucide-check").length;
    expect(ticked()).toBe(0);
    act(() => type(input("password"), "Doctor-Passw0rd!"));
    expect(ticked()).toBe(2);
  });

  it("offers Google to patients only once the server has it set up (review 2.5)", () => {
    const google = () => host.querySelector<HTMLAnchorElement>('a[href^="/api/auth/patient/google/start"]');
    act(() => root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />));
    expect(google()).toBeNull();

    googleOn = true;
    search = "next=" + encodeURIComponent("/doctors/3?practice=4");
    act(() => root.render(<AuthForm portal="patient" mode="register" title="t" subtitle="s" endpoint="/api/auth/patient/register" />));
    expect(google()?.getAttribute("href")).toBe("/api/auth/patient/google/start?next=" + encodeURIComponent("/doctors/3?practice=4"));

    act(() => root.render(<AuthForm portal="doctor" mode="login" title="t" subtitle="s" endpoint="/api/auth/doctor/login" />));
    expect(google()).toBeNull();
  });

  it("says why a Google sign-in came back", () => {
    search = "google=staff";
    act(() => root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />));
    expect(host.textContent).toContain("That email belongs to a doctor or admin account.");
  });

  it("shows and hides the password", () => {
    act(() => root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />));
    const eye = host.querySelector<HTMLButtonElement>('button[aria-label="Show password"]')!;
    expect(input("password").type).toBe("password");
    act(() => eye.click());
    expect(input("password").type).toBe("text");
    expect(host.querySelector('button[aria-label="Hide password"]')).not.toBeNull();
  });

  it("returns to the booking it came from, but never to another site (review 2.8)", async () => {
    search = "next=" + encodeURIComponent("/doctors/3?practice=4&slot=2026-12-06T10:00:00");
    act(() => root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />));
    act(() => {
      type(input("email"), "asha@example.com");
      type(input("password"), "Patient-Passw0rd!x7");
    });
    answers.push({ status: 200, body: { user: { id: 1 } } });
    await submit();
    expect(replace).toHaveBeenCalledWith("/doctors/3?practice=4&slot=2026-12-06T10:00:00");

    act(() => root.unmount());
    root = createRoot(host);
    replace.mockReset();
    search = "next=" + encodeURIComponent("//evil.example/phish");
    act(() => root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />));
    act(() => {
      type(input("email"), "asha@example.com");
      type(input("password"), "Patient-Passw0rd!x7");
    });
    answers.push({ status: 200, body: { user: { id: 1 } } });
    await submit();
    expect(replace).toHaveBeenCalledWith("/appointments");
  });

  it("shows the server's reason when the code is wrong, and stays on the code screen", async () => {
    renderJoin();
    answers.push({ status: 202, body: SENT });
    await submit();
    act(() => type(input("code"), "000000"));
    answers.push({ status: 401, body: { detail: "That code isn't right. 4 tries left." } });
    await submit();
    expect(host.textContent).toContain("That code isn't right. 4 tries left.");
    expect(replace).not.toHaveBeenCalled();
  });

  it("holds the resend button for the countdown", async () => {
    renderJoin();
    answers.push({ status: 202, body: SENT });
    await submit();
    const resend = [...host.querySelectorAll<HTMLButtonElement>("button[type=button]")].find((b) =>
      b.textContent?.includes("new code"),
    )!;
    expect(resend.disabled).toBe(true);
    expect(resend.textContent).toBe("Send a new code in 60s");
  });

  it("shows the code on screen in development, when the server sends one back", async () => {
    renderJoin();
    answers.push({ status: 202, body: { ...SENT, dev_code: "654321" } });
    await submit();
    expect(host.textContent).toContain("Test mode, no email is sent. Your code is 654321");
  });

  it("goes straight in when a verified account signs in", async () => {
    act(() =>
      root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />),
    );
    act(() => {
      type(input("email"), "asha@example.com");
      type(input("password"), "Patient-Passw0rd!x7");
    });
    answers.push({ status: 200, body: { user: { id: 1 } } });
    await submit();
    expect(replace).toHaveBeenCalledWith("/appointments");
    expect(host.textContent).not.toContain("Check your email.");
  });

  it("an unverified account signing in gets the code screen, worded for sign-in", async () => {
    act(() =>
      root.render(<AuthForm portal="patient" mode="login" title="t" subtitle="s" endpoint="/api/auth/patient/login" />),
    );
    act(() => {
      type(input("email"), "asha@example.com");
      type(input("password"), "Patient-Passw0rd!x7");
    });
    answers.push({ status: 200, body: SENT });
    await submit();
    expect(replace).not.toHaveBeenCalled();
    expect(host.textContent).toContain("You'll only need to do this once.");
  });
});
