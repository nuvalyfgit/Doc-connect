import { Suspense } from "react";
import { AuthForm, PortalLink } from "@/components/auth-form";
import { Logo } from "@/components/ui";

export const metadata = { title: "Clinic dashboard sign in" };

export default function AdminLogin() {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <div className="flex flex-col px-6 py-6 sm:px-12">
        <Logo />
        <div className="flex flex-1 items-center py-16">
          <Suspense>
            <AuthForm
              portal="admin"
              mode="login"
              title={<>Clinic dashboard.</>}
              subtitle="For clinic managers and platform admins."
              endpoint="/api/auth/admin/login"
              footer={<>Doctor? <PortalLink href="/doctor/login">Use the doctor portal</PortalLink></>}
            />
          </Suspense>
        </div>
      </div>
      <div className="relative hidden overflow-hidden border-l border-line bg-mint-50 lg:block">
        <div className="dot-grid absolute inset-0" />
        <div className="relative grid h-full content-center gap-4 p-14">
          {[
            ["Today", "42", "bookings across 3 doctors"],
            ["Waiting now", "07", "everyone has a live ETA"],
            ["No-show rate", "4%", "down since live reminders"],
          ].map(([l, v, s], i) => (
            <div key={l} className="flex animate-rise items-center justify-between rounded-xl border border-line bg-white p-6 shadow-[6px_6px_0_0_var(--color-brand)]" style={{ animationDelay: `${i * 120}ms`, marginLeft: `${i * 2.5}rem` }}>
              <div>
                <div className="eyebrow text-ink-3">{l}</div>
                <div className="mt-1 text-sm text-ink-2">{s}</div>
              </div>
              <div className="display text-4xl font-extrabold text-brand">{v}</div>
            </div>
          ))}
          <p className="eyebrow mt-4 text-ink-3">Illustration</p>
        </div>
      </div>
    </div>
  );
}
