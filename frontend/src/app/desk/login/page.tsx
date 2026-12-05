import { Suspense } from "react";
import { AuthForm, PortalLink } from "@/components/auth-form";
import { Logo } from "@/components/ui";

export const metadata = { title: "Front desk sign in" };

/** Receptionists sign in here (product review 4.1). Accounts come from a doctor's invitation. */
export default function DeskLogin() {
  return (
    <div className="flex min-h-dvh flex-col px-6 py-6 sm:px-12">
      <Logo />
      <div className="flex flex-1 items-center justify-center py-16">
        <Suspense>
          <AuthForm
            portal="desk"
            mode="login"
            title={<>Front desk.</>}
            subtitle="For clinic receptionists. Your doctor sends you an invitation by email first."
            endpoint="/api/auth/desk/login"
            footer={<>Doctor? <PortalLink href="/doctor/login">Use the doctor portal</PortalLink></>}
          />
        </Suspense>
      </div>
    </div>
  );
}
