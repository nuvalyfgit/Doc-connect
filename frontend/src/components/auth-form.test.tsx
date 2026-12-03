// @vitest-environment jsdom
//
// The email-code step of sign-up and sign-in, driven the way a person drives it: fill
// the form, submit, read the screen, type the code. fetch is the only thing stubbed,
// so these exercise the real request bodies and the real branching on the answers.

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(""),
}));
vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: async () => undefined }),
}));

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
  replace.mockReset();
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
      <AuthForm dark portal="doctor" mode="register" title="Join" subtitle="s" endpoint="/api/auth/doctor/join" passwordMinLength={12} />,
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

    answers.push({ status: 200, body: { user: {}, next: "/doctor/onboarding" } });
    await submit();
    expect(calls[1]).toEqual({
      url: "/api/auth/doctor/email-code/verify",
      body: { verification_token: SENT.verification_token, code: "123456" },
    });
    expect(replace).toHaveBeenCalledWith("/doctor/onboarding");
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
