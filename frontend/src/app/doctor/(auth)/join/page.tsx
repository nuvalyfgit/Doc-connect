import { Suspense } from "react";
import { AuthForm, PortalLink } from "@/components/auth-form";

export const metadata = { title: "Join as a doctor" };

// Email sign-up for now: the account is created once the emailed code is entered, then
// onboarding collects the registration details. Mobile sign-up returns with SMS.
export default function DoctorJoin() {
  return (
    <Suspense>
      <AuthForm
        dark
        portal="doctor"
        mode="register"
        title={<>Bring your clinic online.</>}
        subtitle="Create your account with your email. We check your medical registration before patients can book you, usually within a working day."
        endpoint="/api/auth/doctor/join"
        passwordHint="At least 12 characters. Mix three of: lowercase, uppercase, numbers, symbols, or use 16+."
        passwordMinLength={12}
        footer={<>Already registered? <PortalLink href="/doctor/login">Sign in</PortalLink></>}
      />
    </Suspense>
  );
}
